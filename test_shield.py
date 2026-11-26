"""The shield of the web server (deploy/shield.py): what it hands to the firewall, and its list of blocked addresses.
nft itself only exists on the server: here it is replaced by a stand-in, and `univpop-shield --test` checks the real one."""
import importlib.util
import os
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("shield", os.path.join(os.path.dirname(__file__), "deploy", "shield.py"))
shield = importlib.util.module_from_spec(spec)
spec.loader.exec_module(shield)


class TheList(unittest.TestCase):
    def test_addresses_ranges_and_comments(self):
        nets, odd = shield.read_list("# kept out\n\n9.8.7.6\n10.1.0.0/16   # a range\n2a01:e0a:1:2::3\n")
        self.assertEqual(shield.split(nets), [["9.8.7.6", "10.1.0.0/16"], ["2a01:e0a:1:2::3"]])
        self.assertEqual(odd, [])

    def test_a_line_that_is_no_address_is_set_aside_not_obeyed(self):
        nets, odd = shield.read_list("hello\n9.8.7.6\n1.2.3\n")
        self.assertEqual(shield.split(nets), [["9.8.7.6"], []])
        self.assertEqual(odd, ["hello", "1.2.3"])

    def test_half_the_internet_cannot_be_blocked_by_a_typing_mistake(self):
        for wide in ("0.0.0.0/0", "9.0.0.0/8", "::/0", "2a01::/16"):
            self.assertRaises(shield.Refused, shield.net, wide)
            self.assertEqual(shield.read_list(wide)[1], [wide])
        self.assertEqual(str(shield.net("9.8.0.0/16")), "9.8.0.0/16")

    def test_doubles_and_addresses_inside_a_range_count_once(self):
        nets, _ = shield.read_list("9.8.7.6\n9.8.7.6\n9.8.0.0/16\n")
        self.assertEqual(shield.split(nets), [["9.8.0.0/16"], []])


class TheRules(unittest.TestCase):
    def test_the_cap_is_on_the_web_ports_only(self):
        text = shield.rules()
        self.assertIn("tcp dport { 80, 443 } ct state new add @held4 { ip saddr ct count over 1000 } reject with tcp reset", text)
        for line in text.splitlines():
            if line.strip().endswith(("drop", "reset")):       # left open, nothing is refused elsewhere
                self.assertTrue(line.strip().startswith("tcp dport { 80, 443 } "), line)
        self.assertIn("policy accept;", text)

    def test_shut_ssh_is_let_in_before_anything_else_is_looked_at(self):
        body = [l.strip() for l in shield.rules(shut=(22, 2222)).split("policy accept;\n")[1].splitlines()]
        self.assertEqual(body[:2], ["tcp dport { 22, 2222 } accept", 'iif "lo" accept'])
        self.assertFalse([l for l in body[:1] if "drop" in l or "reject" in l])

    def test_shut_only_ssh_the_web_and_what_the_machine_needs_get_in(self):
        body = [l.strip() for l in shield.rules(shut=(22,)).split("policy accept;\n")[1].splitlines()]
        last = body.index("drop")
        self.assertEqual(body[last + 1:], ["}", "}"])           # the refusal is the very last rule
        lets = [l for l in body[:last] if l.endswith("accept")]
        self.assertEqual(lets, ["tcp dport { 22 } accept", 'iif "lo" accept', "ct state established,related accept",
                                "tcp dport { 80, 443 } accept", "meta l4proto { icmp, ipv6-icmp } accept",
                                "udp dport { 68, 546 } accept"])
        cap = body.index(next(l for l in body if "@held4 {" in l))
        self.assertLess(cap, body.index("ct state established,related accept"))   # the cap still comes before the web is let in
        self.assertLess(body.index("tcp dport { 80, 443 } ip saddr @blocked4 drop"), body.index("tcp dport { 80, 443 } accept"))

    def test_left_open_the_rules_are_the_ones_from_before(self):
        self.assertNotIn("accept\n", shield.rules())
        self.assertNotIn('iif "lo"', shield.rules())
        self.assertFalse([l for l in shield.rules().splitlines() if l.strip() == "drop"])

    def test_ssh_is_on_22_and_wherever_sshd_says(self):
        real = shield.subprocess.run
        self.addCleanup(setattr, shield.subprocess, "run", real)
        said = lambda out: lambda *a, **k: type("R", (), {"stdout": out, "returncode": 0})()
        shield.subprocess.run = said("port 2222\naddressfamily any\nport 22\nport nope\nport 70000\n")
        self.assertEqual(shield.ssh_ports(), [22, 2222])
        shield.subprocess.run = said("")
        self.assertEqual(shield.ssh_ports(), [22])

        def absent(*a, **k):
            raise OSError("no sshd")
        shield.subprocess.run = absent
        self.assertEqual(shield.ssh_ports(), [22])

    def test_the_table_is_replaced_whole(self):
        self.assertTrue(shield.rules().startswith("table inet univpop\ndelete table inet univpop\ntable inet univpop {\n"))

    def test_blocked_addresses_are_dropped(self):
        nets, _ = shield.read_list("9.8.7.6\n2001:db8::/32\n")
        text = shield.rules(nets)
        self.assertIn("set blocked4 { type ipv4_addr; flags interval; elements = { 9.8.7.6 } }", text)
        self.assertIn("set blocked6 { type ipv6_addr; flags interval; elements = { 2001:db8::/32 } }", text)
        self.assertIn("tcp dport { 80, 443 } ip saddr @blocked4 drop", text)

    def test_an_empty_list_has_no_elements(self):
        self.assertIn("set blocked4 { type ipv4_addr; flags interval; }", shield.rules())

    def test_ipv6_is_counted_per_home_not_per_address(self):
        self.assertIn("add @held6 { ip6 saddr and ffff:ffff:ffff:ff00:: ct count over 1000 }", shield.rules())
        self.assertIn("add @held6 { ip6 saddr ct count over 1000 }", shield.rules(six="address"))
        self.assertNotIn("add @held6", shield.rules(six=""))

    def test_the_trial_uses_the_same_rules_on_another_port(self):
        text = shield.rules(cap=5, ports=(54321,), table="univpop_test")
        self.assertIn("tcp dport { 54321 } ct state new add @held4 { ip saddr ct count over 5 } reject with tcp reset", text)
        self.assertNotIn("univpop {", text)
        self.assertNotIn("80", text.replace("54321", ""))


class Standin:
    """nft, as far as the shield can tell: takes or refuses a set of rules, and remembers what it was given."""
    def __init__(self, refuse=()):
        self.refuse, self.checked, self.loaded = refuse, [], []

    def __call__(self, text, check=False):
        (self.checked if check else self.loaded).append(text)
        bad = next((w for w in self.refuse if w in text), None)
        return (False, f"Error: syntax error near {bad}") if bad else (True, "")


class PutInPlace(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.list = os.path.join(self.dir.name, "etc", "blocked")
        self.real = shield.nft, shield.room, shield.ssh_ports
        self.addCleanup(lambda: [setattr(shield, k, v) for k, v in zip(("nft", "room", "ssh_ports"), self.real)])
        shield.room = lambda *a, **k: None
        shield.ssh_ports = lambda: [22]
        self.mark = os.path.join(self.dir.name, "shut")     # absent: the other ports are left as they are
        self.apply = lambda: shield.apply(self.list, self.said.append, self.mark)
        self.said = []

    def test_checked_first_then_loaded(self):
        shield.nft = nft = Standin()
        self.assertTrue(self.apply())
        self.assertEqual(nft.checked, nft.loaded)
        self.assertEqual(len(nft.loaded), 1)
        self.assertEqual(self.said, ["Shield on: 1000 connections at most per address, 0 blocked"])
        self.assertNotIn(" accept\n", nft.loaded[0])       # as installed, nothing but the web ports is looked at
        self.assertNotIn("\t\tdrop\n", nft.loaded[0])

    def test_asked_to_it_shuts_the_other_ports_and_lets_ssh_in_first(self):
        open(self.mark, "w").close()
        shield.nft = nft = Standin()
        self.assertTrue(self.apply())
        self.assertEqual(self.said, ["Shield on: 1000 connections at most per address, 0 blocked", "Other ports shut: only SSH (22) and the web are answered"])
        self.assertIn("policy accept;\n\t\ttcp dport { 22 } accept\n", nft.loaded[0])
        self.assertTrue(nft.loaded[0].endswith("\t\tdrop\n\t}\n}\n"))

    def test_an_nft_that_refuses_to_shut_the_other_ports_still_gets_the_cap(self):
        open(self.mark, "w").close()
        shield.nft = nft = Standin(refuse=("l4proto",))
        self.assertTrue(self.apply())
        self.assertEqual(len(nft.loaded), 1)
        self.assertNotIn(" accept\n", nft.loaded[0])
        self.assertNotIn("\t\tdrop\n", nft.loaded[0])
        self.assertIn("ct count over 1000", nft.loaded[0])
        self.assertEqual(self.said[1], "Other ports NOT shut: this nft refused those rules")

    def test_the_trial_never_shuts_anything(self):
        shield.nft = nft = Standin()
        shield.selftest(self.said.append)
        self.assertFalse([t for t in nft.loaded if " accept\n" in t or "\t\tdrop\n" in t])

    def test_an_nft_that_does_not_know_the_fine_count_gets_the_plain_one(self):
        shield.nft = nft = Standin(refuse=("ffff:ffff",))
        self.assertTrue(self.apply())
        self.assertEqual(len(nft.checked), 2)
        self.assertEqual(len(nft.loaded), 1)               # what was refused at the check was never loaded
        self.assertIn("add @held6 { ip6 saddr ct count", nft.loaded[0])
        self.assertIn("IPv6 counted per address", self.said[0])

    def test_refused_altogether_it_says_so_and_why(self):
        shield.nft = nft = Standin(refuse=("ct count",))
        self.assertFalse(self.apply())
        self.assertEqual(nft.loaded, [])
        self.assertIn("Shield NOT in place", self.said[0])
        self.assertIn("syntax error near ct count", self.said[0])

    def test_a_machine_without_nft_is_told_what_to_install(self):
        if shield.shutil.which("nft") or os.path.exists("/usr/sbin/nft"):
            self.skipTest("nft is installed here")
        self.assertFalse(self.apply())
        self.assertIn("apt-get install nftables", self.said[0])

    def test_block_then_unblock(self):
        shield.nft = nft = Standin()
        self.assertTrue(shield.edit(self.list, add="9.8.7.6"))
        self.assertFalse(shield.edit(self.list, add="9.8.7.6"))          # already there
        self.assertTrue(shield.edit(self.list, add="2a01:e0a:1:2::3"))
        self.apply()
        self.assertIn("elements = { 9.8.7.6 }", nft.loaded[-1])
        self.assertIn("elements = { 2a01:e0a:1:2::3 }", nft.loaded[-1])
        self.assertEqual(self.said[-1], "Shield on: 1000 connections at most per address, 2 blocked")
        self.assertTrue(shield.edit(self.list, remove="9.8.7.6"))
        self.assertFalse(shield.edit(self.list, remove="9.8.7.6"))
        self.apply()
        self.assertNotIn("9.8.7.6", nft.loaded[-1])
        self.assertEqual(self.said[-1], "Shield on: 1000 connections at most per address, 1 blocked")

    def test_an_address_inside_a_blocked_range_adds_nothing(self):
        self.assertTrue(shield.edit(self.list, add="9.8.0.0/16"))
        self.assertFalse(shield.edit(self.list, add="9.8.7.6"))

    def test_nonsense_is_refused_and_the_list_is_left_alone(self):
        shield.edit(self.list, add="9.8.7.6")
        before = open(self.list).read()
        for bad in ("", "nginx", "0.0.0.0/0", "9.8.7.6; reboot"):
            self.assertRaises(shield.Refused, shield.edit, self.list, add=bad)
        self.assertEqual(open(self.list).read(), before)

    def test_a_line_written_by_hand_that_makes_no_sense_is_reported(self):
        os.makedirs(os.path.dirname(self.list))
        with open(self.list, "w") as f:
            f.write("9.8.7.6\nthe neighbours\n")
        shield.nft = Standin()
        self.apply()
        self.assertEqual(self.said[1], f"  Not understood in {self.list}: the neighbours")

    def test_room_is_made_for_counting_but_never_taken_away(self):
        path = os.path.join(self.dir.name, "max")
        for had, has in (("65536\n", "262144"), ("1048576\n", "1048576\n")):
            with open(path, "w") as f:
                f.write(had)
            self.real[1](path)
            self.assertEqual(open(path).read(), has)
        self.real[1](os.path.join(self.dir.name, "absent"))     # a kernel without this setting: nothing to do

    def test_the_trial_fails_when_nothing_is_cut(self):
        shield.nft = nft = Standin()                       # takes the rules and enforces none of them
        self.assertFalse(shield.selftest(self.said.append))
        self.assertEqual(self.said, ["Test FAILED: with a limit of 5, 8 connections of 8 went through"])
        self.assertIn("ct count over 5 }", nft.loaded[0])
        self.assertEqual(nft.loaded[-1], "delete table inet univpop_test\n")    # and it cleans up after itself

    def test_only_root_and_only_known_orders(self):
        if os.geteuid() == 0:
            self.skipTest("run as root")
        for argv in ([], ["--test"], ["--shut"], ["--open"], ["--block", "9.8.7.6"]):
            with self.assertRaises(SystemExit) as e:
                shield.main(argv)
            self.assertIn("Run this as root", str(e.exception))
        with self.assertRaises(SystemExit) as e:
            shield.main(["--block"])
        self.assertIn("univpop-shield --block ADDRESS", str(e.exception))


class InFrontOfTheSite(unittest.TestCase):
    """deploy/nginx-cache.conf: nginx itself only exists on the server, where install.sh checks it (« Cache on »)."""
    def setUp(self):
        here = os.path.dirname(__file__)
        self.conf = [l.strip() for l in open(os.path.join(here, "deploy", "nginx-cache.conf"), encoding="utf-8")
                     if l.strip() and not l.startswith("#")]
        self.pages = [open(os.path.join(here, p), encoding="utf-8").read() for p in ("index.html", "calendrier.html")]

    def test_what_a_member_reads_is_never_kept_nor_given_from_a_copy(self):
        self.assertIn("proxy_cache_bypass $http_authorization;", self.conf)
        self.assertIn("proxy_no_cache $http_authorization;", self.conf)

    def test_a_copy_lives_two_seconds_and_never_longer_while_the_site_answers(self):
        self.assertIn("proxy_cache_valid 200 301 302 404 2s;", self.conf)
        stale = next(l for l in self.conf if l.startswith("proxy_cache_use_stale"))
        self.assertNotIn("updating", stale)
        self.assertFalse([l for l in self.conf if "background_update" in l])

    def test_the_pages_send_their_link_where_nginx_looks_and_ask_fresh_after_a_change(self):
        for page in self.pages:
            self.assertIn("Authorization:'Bearer '+token", page)
            self.assertIn("if(method!=='GET')wrote=Date.now();", page)
            self.assertIn("Date.now()-wrote<3000", page)   # longer than the two seconds of a copy


if __name__ == "__main__":
    unittest.main()
