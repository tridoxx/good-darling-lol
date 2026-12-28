import importlib.util
import os
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load_tray():
    spec = importlib.util.spec_from_file_location(
        'vanguard_tray', ROOT / 'tools' / 'vanguard-tray.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VanguardTrayTests(unittest.TestCase):
    def setUp(self):
        self.tray = load_tray()
        self.tmp = tempfile.TemporaryDirectory()
        self.proc = Path(self.tmp.name) / 'proc'
        self.proc.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def write_pid(self, pid, comm, cmdline, maps=None):
        directory = self.proc / str(pid)
        directory.mkdir()
        (directory / 'comm').write_text(comm + '\n')
        (directory / 'cmdline').write_text(cmdline.replace(' ', '\0'))
        if maps is not None:
            (directory / 'maps').write_text(maps)

    def test_finds_daemon_by_comm(self):
        self.write_pid(4242, 'vgc', '/Applications/League of Legends.app/Contents/LoL/vgc')
        self.assertEqual(self.tray.find_vanguard(str(self.proc)), [4242])

    def test_finds_by_framework_path_in_cmdline(self):
        self.write_pid(7, 'helper',
                       '/Users/u/.darling/prefix/System/Library/PrivateFrameworks/mvg.framework/Vanguard')
        self.assertEqual(self.tray.find_vanguard(str(self.proc)), [7])

    def test_finds_framework_mapped_inside_the_client(self):
        # The macOS framework runs dlopen'ed inside LeagueClient: the process
        # keeps the client's name, only its maps give Vanguard away.
        self.write_pid(2053649, 'LeagueClient',
                       '/home/u/.darling/Applications/League of Legends.app/Contents/LoL/'
                       'LeagueClient.app/Contents/MacOS/LeagueClientUx',
                       maps='55d1e2a00000-55d1e2a01000 r-xp 00000000 08:01 12345 /usr/bin/LeagueClientUx\n'
                            '7f8a4c000000-7f8a4c800000 r-xp 00000000 08:01 67890 '
                            '/home/u/.darling/Applications/League of Legends.app/Contents/LoL/'
                            'LeagueClient.app/Contents/Frameworks/mvg.framework/mvg\n')
        self.assertEqual(self.tray.find_vanguard(str(self.proc)), [2053649])

    def test_ignores_processes_without_framework_mapping(self):
        self.write_pid(9, 'LeagueClient', '/home/u/.darling/prefix/LeagueClientUx',
                       maps='55d1e2a00000-55d1e2a01000 r-xp 00000000 08:01 12345 /usr/lib/libc.so.6\n')
        self.assertEqual(self.tray.find_vanguard(str(self.proc)), [])

    def test_unreadable_maps_is_ignored(self):
        # A pid whose maps cannot be read (gone, or not ours) must not crash
        # the scan or match anything.
        self.write_pid(10, 'helper', '/opt/helper/run')
        self.assertEqual(self.tray.find_vanguard(str(self.proc)), [])

    def test_status_is_always_active(self):
        idle = self.tray.tray_values(False)
        active = self.tray.tray_values(True)
        # ubuntu-appindicators hides Passive items entirely, so Status must
        # never drop below Active; the state lives in the icon and tooltip.
        self.assertEqual(idle['Status'], 'Active')
        self.assertEqual(active['Status'], 'Active')
        self.assertEqual(idle['IconName'], 'vanguard-stopped')
        self.assertEqual(active['IconName'], 'vanguard-running')
        self.assertIn('not running', idle['ToolTipStatus'].lower())
        self.assertIn('league client', idle['ToolTipStatus'].lower())
        self.assertIn('running', active['ToolTipStatus'].lower())

    def test_icon_theme_dir_writes_red_and_green_shields(self):
        icon_dir = Path(self.tray.ensure_icon_theme_dir(self.tmp.name))
        running = (icon_dir / 'vanguard-running.svg').read_text()
        stopped = (icon_dir / 'vanguard-stopped.svg').read_text()
        self.assertIn('#22c55e', running)
        self.assertIn('#ef4444', stopped)

    def test_ignores_unrelated_and_near_miss_processes(self):
        self.write_pid(1, 'bash', '/usr/bin/bash --login')
        self.write_pid(2, 'vgclient', '/opt/vgclient/run')
        self.assertEqual(self.tray.find_vanguard(str(self.proc)), [])

    def test_missing_proc_root_is_empty(self):
        self.assertEqual(self.tray.find_vanguard(str(self.proc / 'nope')), [])

    def test_menu_items_are_title_plus_live_status(self):
        idle = self.tray.menu_items(False)
        active = self.tray.menu_items(True)
        # Item 1: disabled title row.
        self.assertEqual(idle[0][0], 1)
        self.assertEqual(idle[0][1]["label"], "Vanguard (Darling)")
        self.assertFalse(idle[0][1]["enabled"])
        self.assertTrue(idle[0][1]["visible"])
        # Item 2: the live status, enabled so the shell renders it as a row.
        self.assertEqual(idle[1][0], 2)
        self.assertEqual(active[1][1]["label"], "Vanguard status: Running")
        self.assertEqual(idle[1][1]["label"], "Vanguard status: Not running (starts with League client)")
        self.assertTrue(idle[1][1]["enabled"])
        self.assertTrue(active[1][1]["enabled"])

    def test_menu_layout_is_rooted_at_zero_with_both_rows(self):
        layout = self.tray.menu_layout(True)
        self.assertEqual(layout[0], 0)
        self.assertEqual(layout[1]["label"], "Vanguard")
        self.assertEqual([child[0] for child in layout[2]], [1, 2])
        self.assertEqual(layout[2][1][1]["label"], "Vanguard status: Running")
        idle = self.tray.menu_layout(False)
        self.assertEqual(idle[2][1][1]["label"], "Vanguard status: Not running (starts with League client)")

    def test_menu_layout_recursion_depth(self):
        # depth 0 returns only the root; positive depths walk that many levels.
        self.assertEqual(self.tray.menu_layout(True, recursion_depth=0)[2], [])
        depth_one = self.tray.menu_layout(True, recursion_depth=1)
        self.assertEqual(len(depth_one[2]), 2)
        self.assertEqual(depth_one[2][0][2], [])
        self.assertEqual(depth_one[2][1][2], [])

    def test_menu_layout_filters_property_names(self):
        layout = self.tray.menu_layout(True, property_names=("label",))
        self.assertEqual(layout[1], {"label": "Vanguard"})
        self.assertEqual(layout[2][0][1], {"label": "Vanguard (Darling)"})
        self.assertEqual(layout[2][1][1], {"label": "Vanguard status: Running"})
        # An empty request keeps every property.
        full = self.tray.menu_layout(True, property_names=())
        self.assertFalse(full[2][0][1]["enabled"])
        self.assertTrue(full[2][1][1]["enabled"])

    def test_introspection_declares_the_dbusmenu_api(self):
        xml = self.tray.MENU_INTROSPECTION
        for method in ("GetLayout", "GetGroupProperties", "GetProperty", "Event", "AboutToShow"):
            self.assertIn('<method name="%s"' % method, xml)
        self.assertIn('<signal name="LayoutUpdated"', xml)
        item_xml = self.tray.INTROSPECTION
        self.assertIn('org.kde.StatusNotifierItem', item_xml)
        self.assertIn('name="ItemIsMenu"', item_xml)
        self.assertIn('name="Menu"', item_xml)

    def test_tray_registers_over_gio_not_dbus_python(self):
        # dbus-python 1.4.0 cannot serialize the dbusmenu GetLayout reply
        # u(ia{sv}av); the tray must use Gio + GLib.Variant instead.
        source = (ROOT / 'tools' / 'vanguard-tray.py').read_text()
        self.assertIn('from gi.repository import Gio, GLib', source)
        self.assertNotIn('import dbus', source)

    def test_launcher_starts_tray_only_when_opted_in(self):
        launcher = (ROOT / 'tools' / 'run-riot-client.sh').read_text()
        self.assertIn('RCLOL_VANGUARD_TRAY', launcher)
        self.assertIn('vanguard-tray.py', launcher)

    def test_desktop_run_enables_tray_by_default(self):
        desktop_run = (ROOT / 'scripts' / 'desktop-run.sh').read_text()
        self.assertIn('RCLOL_VANGUARD_TRAY="${RCLOL_VANGUARD_TRAY:-1}"', desktop_run)

    def test_run_sh_enables_tray_with_display(self):
        run_sh = (ROOT / 'scripts' / 'run.sh').read_text()
        self.assertIn('RCLOL_VANGUARD_TRAY="${RCLOL_VANGUARD_TRAY:-1}"', run_sh)


if __name__ == '__main__':
    unittest.main()