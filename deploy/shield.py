#!/usr/bin/env python3
"""The shield of the web server, in the firewall of the machine (nftables).

No single address may hold more than CAP connections to the site at once: past that its new ones are refused until
it lets go of some, so one machine cannot take every place and leave everyone else outside. The addresses listed
in /etc/univpop/blocked are not answered at all on the web ports.

As installed, only the web ports are concerned: nothing here can lock anyone out of SSH. Asked to (--shut), it
also shuts every other door of the machine: from outside, only SSH and the web are then answered (and ping). SSH
is let in by the very first rule, before anything else is looked at.

    sudo univpop-shield                    puts it in place (install.sh does it, and every start of the machine)
    sudo univpop-shield --block ADDRESS    refuses an address or a range from now on, restarts included
    sudo univpop-shield --unblock ADDRESS  answers it again
    sudo univpop-shield --test             checks on a spare port that this machine really cuts past the limit
    sudo univpop-shield --shut             from now on, refuses from outside all that is neither SSH nor the web
    sudo univpop-shield --open             leaves the other ports as they are again
    sudo univpop-shield --off              removes it
"""
import ipaddress
import os
import shutil
import socket
import subprocess
import sys

CAP = 1000            # a campus or a phone network can sit behind one address: this must stay well above a real crowd
PORTS = (80, 443)
LIST = "/etc/univpop/blocked"
TABLE = "univpop"
TRACKED = "/proc/sys/net/netfilter/nf_conntrack_max"
ROOM = 262144         # connections the kernel follows at once: counting them per address must not run out of room
WIDEST = {4: 16, 6: 32}   # a wider range than this is a typing mistake, not an attacker
SSH = 22              # always let in, with whatever other port sshd says it listens on
SHUT = "/etc/univpop/shut"   # this file is there: the other ports are shut (--shut), restarts included


class Refused(Exception):
    pass


def net(text):
    try:
        n = ipaddress.ip_network(text.strip(), strict=False)
    except ValueError:
        raise Refused(f"Not an address: {text.strip()!r}")
    if n.prefixlen < WIDEST[n.version]:
        raise Refused(f"Too wide to block: {n}")
    return n


def read_list(text):
    """The networks of a list (one address or range per line, # for a comment), and the lines that are neither."""
    nets, odd = [], []
    for line in text.splitlines():
        line = line.split("#")[0].strip()
        if not line:
            continue
        try:
            nets.append(net(line))
        except Refused:
            odd.append(line)
    return nets, odd


def split(nets):
    """The IPv4 ones then the IPv6 ones, as text, without doubles: a single address is written without its /32."""
    name = lambda n: str(n.network_address) if n.num_addresses == 1 else str(n)
    return [[name(n) for n in ipaddress.collapse_addresses(x for x in nets if x.version == v)] for v in (4, 6)]


def ssh_ports():
    """The ports SSH is reached on: 22, and what sshd itself says."""
    try:
        r = subprocess.run([shutil.which("sshd") or "/usr/sbin/sshd", "-T"], capture_output=True, text=True)
        said = [int(x.split()[1]) for x in r.stdout.splitlines() if x.startswith("port ") and x.split()[1].isdigit()]
    except (OSError, IndexError):
        said = []
    return sorted({SSH, *(p for p in said if 0 < p < 65536)})


def rules(nets=(), cap=CAP, ports=PORTS, table=TABLE, six="range", shut=()):
    """What nft loads, in one go: the table is replaced whole or left as it was.
    six: how IPv6 is counted — "range" (per /56: one home holds many addresses), "address", or "" (left alone).
    shut: the SSH ports. Given, everything that is neither SSH nor the web is refused from outside; empty, only the
    web ports are looked at and the rest of the machine is left as it is."""
    v4, v6 = split(nets)
    web = "tcp dport { " + ", ".join(str(p) for p in ports) + " }"
    elems = lambda a: " elements = { " + ", ".join(a) + " }" if a else ""
    over = f"ct count over {cap} }} reject with tcp reset"
    out = [f"table inet {table}", f"delete table inet {table}", f"table inet {table} {{",
           f"\tset blocked4 {{ type ipv4_addr; flags interval;{elems(v4)} }}",
           f"\tset blocked6 {{ type ipv6_addr; flags interval;{elems(v6)} }}",
           "\tset held4 { type ipv4_addr; size 65535; flags dynamic; }",
           "\tset held6 { type ipv6_addr; size 65535; flags dynamic; }",
           "\tchain web {",
           "\t\ttype filter hook input priority 0; policy accept;"]
    if shut:  # first of all, whatever comes after: SSH, and the machine talking to itself
        out += ["\t\ttcp dport { " + ", ".join(str(p) for p in shut) + " } accept", '\t\tiif "lo" accept']
    out += [f"\t\t{web} ip saddr @blocked4 drop",
           f"\t\t{web} ip6 saddr @blocked6 drop",
           f"\t\t{web} ct state new add @held4 {{ ip saddr {over}"]
    if six:
        key = "ip6 saddr and ffff:ffff:ffff:ff00::" if six == "range" else "ip6 saddr"
        out.append(f"\t\t{web} ct state new add @held6 {{ {key} {over}")
    if shut:
        out += ["\t\tct state established,related accept",       # the answers to what the machine itself asked for
                f"\t\t{web} accept",
                "\t\tmeta l4proto { icmp, ipv6-icmp } accept",      # ping, and what IPv6 needs to find its neighbours
                "\t\tudp dport { 68, 546 } accept",                 # the machine being given its own address (DHCP)
                "\t\tdrop"]
    return "\n".join(out + ["\t}", "}", ""])


def nft(text, check=False):
    """Hands a set of rules to nft. With check, nothing changes: nft only says whether it would take them."""
    exe = shutil.which("nft") or "/usr/sbin/nft"
    try:
        r = subprocess.run([exe] + (["-c"] if check else []) + ["-f", "-"], input=text, capture_output=True, text=True)
    except OSError:
        return False, "nft is not installed: apt-get install nftables"
    return r.returncode == 0, (r.stderr or r.stdout).strip()


def listed(path=LIST):
    try:
        with open(path, encoding="utf-8") as f:
            return read_list(f.read())
    except FileNotFoundError:
        return [], []


def room(path=TRACKED, least=ROOM):
    try:
        with open(path) as f:
            now = int(f.read())
        if now < least:
            with open(path, "w") as f:
                f.write(str(least))
    except (OSError, ValueError):
        pass


def load(shut=(), **kw):
    """Loads the rules, in the finest way of counting IPv6 that this nft knows, and with the other ports shut if it
    takes that. Returns the way IPv6 is counted and whether they are shut, or None, False and why."""
    why = ""
    for doors in ((shut, ()) if shut else ((),)):
        for six in ("range", "address", ""):
            text = rules(six=six, shut=doors, **kw)
            ok, why = nft(text, check=True)
            if ok:
                ok, why = nft(text)
            if ok:
                return six, bool(doors), ""
    return None, False, why


def apply(path=LIST, log=print, mark=SHUT):
    nets, odd = listed(path)
    doors = ssh_ports() if os.path.exists(mark) else []
    six, shut, why = load(nets=nets, shut=doors)
    if six is None:
        log("Shield NOT in place: nft refused the rules\n  " + why.replace("\n", "\n  "))
        return False
    room()
    log(f"Shield on: {CAP} connections at most per address, {len(split(nets)[0] + split(nets)[1])} blocked"
        + ("" if six == "range" else " (IPv6 counted per address)" if six else " (IPv6 not counted)"))
    if doors:
        log("Other ports shut: only SSH (" + ", ".join(map(str, doors)) + ") and the web are answered" if shut
            else "Other ports NOT shut: this nft refused those rules")
    for line in odd:
        log(f"  Not understood in {path}: {line}")
    return True


def edit(path, add=None, remove=None):
    """Writes the list with one network more or less. Says whether anything changed."""
    nets, _ = listed(path)
    adding = remove is None
    want = net(str((add if adding else remove) or ""))
    if adding and any(want.version == n.version and want.subnet_of(n) for n in nets):
        return False
    after = nets + [want] if adding else [n for n in nets if n != want]
    if len(after) == len(nets):
        return False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("# Addresses the web server does not answer. One per line; then: sudo univpop-shield\n")
        f.write("".join(s + "\n" for half in split(after) for s in half))
    os.replace(tmp, path)
    return True


def selftest(log=print, cap=5, tries=8):
    """The same rules on a spare port of this machine, with a limit of 5: of 8 connections held open, 5 must pass."""
    with socket.socket() as srv:
        srv.bind(("127.0.0.1", 0))
        srv.listen(tries * 2)
        port = srv.getsockname()[1]
        six, _, why = load(cap=cap, ports=(port,), table=TABLE + "_test")
        if six is None:
            log("Test not run: nft refused the rules\n  " + why.replace("\n", "\n  "))
            return False
        held, passed = [], 0
        try:
            for _ in range(tries):
                s = socket.socket()
                s.settimeout(2)
                held.append(s)
                try:
                    s.connect(("127.0.0.1", port))
                    passed += 1
                except OSError:
                    pass
        finally:
            for s in held:
                s.close()
            nft(f"delete table inet {TABLE}_test\n")
    good = passed == cap
    log(f"Test {'passed' if good else 'FAILED'}: with a limit of {cap}, {passed} connections of {tries} went through")
    return good


def main(argv):
    if argv in ([], ["--test"], ["--off"], ["--shut"], ["--open"]) or (len(argv) == 2 and argv[0] in ("--block", "--unblock")):
        if os.geteuid() != 0:
            raise SystemExit("Run this as root: sudo univpop-shield " + " ".join(argv))
    else:
        raise SystemExit(__doc__)
    if argv == ["--test"]:
        return 0 if selftest() else 1
    if argv == ["--off"]:
        nft(f"table inet {TABLE}\ndelete table inet {TABLE}\n")
        print("Shield off")
        return 0
    if argv == ["--shut"]:
        os.makedirs(os.path.dirname(SHUT), exist_ok=True)
        open(SHUT, "w").close()
    elif argv == ["--open"]:
        if os.path.exists(SHUT):
            os.unlink(SHUT)
    elif argv:
        try:
            changed = edit(LIST, **{"add" if argv[0] == "--block" else "remove": argv[1]})
        except Refused as e:
            raise SystemExit(str(e))
        print(("Blocked" if argv[0] == "--block" else "Answered again") if changed else "Nothing to change")
    return 0 if apply() else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
