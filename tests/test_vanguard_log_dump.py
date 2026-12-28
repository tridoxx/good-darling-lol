"""Vanguard log dump: every source stays in its own file, nothing mixes."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
DUMP = ROOT / 'tools' / 'vanguard-log-dump.py'
LAUNCHER = ROOT / 'tools' / 'run-riot-client.sh'
SH = shutil.which('sh')


def launcher_text(start, end):
    """The launcher source from the first `start` up to the next `end`."""
    source = LAUNCHER.read_text()
    begin = source.index(start)
    return source[begin:source.index(end, begin)]


def make_prefix(root):
    """A fake prefix with one distinguishable Vanguard source per client."""
    root.mkdir(parents=True, exist_ok=True)
    riot_dir = root / 'Users' / 'tridoxx' / 'Library' / 'Logs' / 'Riot Games' / 'Riot Client' / 'Riot Client Logs'
    riot_dir.mkdir(parents=True)
    (riot_dir / '2026-12-27.log').write_text(
        'INFO vanguard service start RC-VG-1\n'
        'INFO unrelated riot line RC-ONLY-1\n'
        'ERROR vanguard handshake failed RC-VG-2\n')
    electron_dir = root / 'Users' / 'tridoxx' / 'Library' / 'Logs' / 'Riot Games' / 'Riot Client' / \
        'Riot Client Electron Logs'
    electron_dir.mkdir(parents=True)
    (electron_dir / 'electron.log').write_text('WARN vanguard plugin delayed RC-ELECTRON-VG-1\n')
    league_dir = root / 'Applications' / 'League of Legends.app' / 'Contents' / 'LoL' / 'Logs' / \
        'LeagueClient Logs'
    league_dir.mkdir(parents=True)
    (league_dir / '2026-12-27.log').write_text(
        'WARN Vanguard plugin missing LC-VG-1\n'
        'INFO unrelated league line LC-ONLY-1\n')
    game_dir = league_dir.parent / 'GameLogs' / '2026-12-27-120000'
    game_dir.mkdir(parents=True)
    (game_dir / 'r3dlog.txt').write_text(
        'MvgState: init GAME-VG-1\n'
        'normal r3d line GAME-ONLY-1\n')
    daemon = root / 'Library' / 'Application Support' / 'Riot Vanguard'
    daemon.mkdir(parents=True)
    (daemon / 'vgc.log').write_text('vgc daemon line VGDAEMON-VG-1\n')
    return root


def run_dump(prefix, out, *extra):
    result = subprocess.run(['python3', str(DUMP), '--prefix', str(prefix), '--out', str(out), *extra],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    return result


class VanguardLogDumpTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='vanguard log dump ')
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.prefix = make_prefix(self.root / 'prefix')
        self.out = self.root / 'logs'

    def test_one_file_per_source(self):
        run_dump(self.prefix, self.out)
        names = {path.name for path in self.out.iterdir()}
        self.assertEqual(names, {'riot-client-vanguard.log', 'league-client-vanguard.log',
                                 'league-game-vanguard.log', 'vanguard-daemon-vgc.log',
                                 'vanguard-proc.log'})

    def test_riot_client_lines_stay_in_the_riot_file(self):
        run_dump(self.prefix, self.out)
        riot = (self.out / 'riot-client-vanguard.log').read_text()
        league = (self.out / 'league-client-vanguard.log').read_text()
        game = (self.out / 'league-game-vanguard.log').read_text()
        self.assertIn('RC-VG-1', riot)
        self.assertIn('RC-VG-2', riot)
        self.assertIn('RC-ELECTRON-VG-1', riot)
        self.assertNotIn('LC-VG-1', riot)
        self.assertNotIn('GAME-VG-1', riot)
        self.assertNotIn('VGDAEMON-VG-1', riot)
        # Non-Vanguard lines of the same source are dropped, not mixed in.
        self.assertNotIn('RC-ONLY-1', riot)

    def test_league_client_lines_stay_in_the_league_file(self):
        run_dump(self.prefix, self.out)
        riot = (self.out / 'riot-client-vanguard.log').read_text()
        league = (self.out / 'league-client-vanguard.log').read_text()
        self.assertIn('LC-VG-1', league)
        self.assertNotIn('RC-VG-1', league)
        self.assertNotIn('RC-ELECTRON-VG-1', league)
        self.assertNotIn('GAME-VG-1', league)
        self.assertNotIn('LC-ONLY-1', league)

    def test_game_mvg_lines_stay_in_the_game_file(self):
        run_dump(self.prefix, self.out)
        game = (self.out / 'league-game-vanguard.log').read_text()
        self.assertIn('GAME-VG-1', game)
        self.assertNotIn('GAME-ONLY-1', game)
        self.assertNotIn('LC-VG-1', game)
        self.assertNotIn('RC-VG-1', game)

    def test_daemon_logs_get_their_own_file(self):
        run_dump(self.prefix, self.out)
        daemon = (self.out / 'vanguard-daemon-vgc.log').read_text()
        self.assertIn('VGDAEMON-VG-1', daemon)
        self.assertNotIn('RC-VG-1', daemon)
        self.assertNotIn('LC-VG-1', daemon)

    def test_missing_sources_still_produce_their_files(self):
        empty = self.root / 'empty prefix'
        empty.mkdir()
        run_dump(empty, self.out)
        riot = (self.out / 'riot-client-vanguard.log').read_text()
        league = (self.out / 'league-client-vanguard.log').read_text()
        self.assertIn('no Vanguard lines found', riot)
        self.assertIn('no Vanguard lines found', league)
        self.assertIn('no daemon logs found', (self.out / 'vanguard-daemon.log').read_text())

    def test_refresh_rewrites_without_mixing(self):
        run_dump(self.prefix, self.out)
        (self.prefix / 'Users' / 'tridoxx' / 'Library' / 'Logs' / 'Riot Games' / 'Riot Client' /
         'Riot Client Logs' / '2026-12-27.log').write_text(
            'INFO vanguard second pass RC-VG-3\n')
        run_dump(self.prefix, self.out)
        riot = (self.out / 'riot-client-vanguard.log').read_text()
        self.assertIn('RC-VG-3', riot)
        self.assertNotIn('RC-VG-1', riot)
        self.assertNotIn('LC-VG-1', riot)


def load_dump():
    """Import tools/vanguard-log-dump.py as a module (it has no package)."""
    spec = importlib.util.spec_from_file_location('vanguard_log_dump', DUMP)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class VanguardProcSnapshotTest(unittest.TestCase):
    """vanguard-proc.log must also catch mvg.framework mapped inside clients."""
    def setUp(self):
        self.dump = load_dump()
        self.tmp = tempfile.TemporaryDirectory(prefix='vanguard proc ')
        self.addCleanup(self.tmp.cleanup)
        self.proot = Path(self.tmp.name) / 'proc'
        self.proot.mkdir()

    def write_pid(self, pid, comm, cmdline, maps=None):
        directory = self.proot / str(pid)
        directory.mkdir()
        (directory / 'comm').write_text(comm + '\n')
        (directory / 'cmdline').write_text(cmdline.replace(' ', '\0'))
        if maps is not None:
            (directory / 'maps').write_text(maps)

    def test_detects_framework_mapped_inside_the_client(self):
        # mvg.framework runs dlopen'ed inside LeagueClient: the process keeps
        # the client's name, only its maps give Vanguard away.
        self.write_pid(
            2053649, 'LeagueClient',
            '/Applications/League of Legends.app/Contents/LoL/LeagueClient.app/'
            'Contents/MacOS/LeagueClient --riotclient-app-port=45721',
            maps='55d1e2a00000-55d1e2a01000 r-xp 00000000 08:01 1 /usr/lib/libc.so.6\n'
                 '7f8a4c000000-7f8a4c800000 r-xp 00000000 08:01 2 '
                 '/Applications/League of Legends.app/Contents/LoL/LeagueClient.app/'
                 'Contents/Frameworks/mvg.framework/mvg\n')
        lines = self.dump.proc_snapshot(str(self.proot))
        self.assertEqual(len(lines), 1)
        self.assertIn('2053649 LeagueClient (mvg.framework mapped)', lines[0])
        self.assertIn('--riotclient-app-port=45721', lines[0])

    def test_daemon_matches_by_name_without_maps(self):
        self.write_pid(4242, 'vgc',
                       '/Applications/League of Legends.app/Contents/LoL/vgc')
        lines = self.dump.proc_snapshot(str(self.proot))
        self.assertEqual(lines, ['4242 vgc /Applications/League of Legends.app/Contents/LoL/vgc'])

    def test_processes_without_framework_are_skipped(self):
        self.write_pid(9, 'LeagueClient', '/home/u/LeagueClientUx',
                       maps='55d1e2a00000-55d1e2a01000 r-xp 00000000 08:01 1 /usr/lib/libc.so.6\n')
        self.assertEqual(self.dump.proc_snapshot(str(self.proot)), [])

    def test_missing_proc_root_is_empty(self):
        self.assertEqual(self.dump.proc_snapshot(str(self.proot / 'nope')), [])


class VanguardLogLauncherTest(unittest.TestCase):
    """The launcher's log-dir block: explicit directory wins, RCLOL_VANGUARD_LOGS=1
    falls back to build/vanguard-logs/<timestamp> under the project root."""
    BLOCK = launcher_text('vanguard_log_dir=\n', '# Opt-in Vanguard status tray')
    TRAY_BLOCK = launcher_text('# Opt-in Vanguard status tray', '# Detached dumper')
    DUMPER_BLOCK = launcher_text('# Detached dumper', '# --- NVIDIA Vulkan ICD pin')

    def run_block(self, block, **env):
        tmp = tempfile.mkdtemp(prefix='vanguard launcher ')
        self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
        script = Path(tmp) / 'block.sh'
        script.write_text(block.replace('@PROJECT_ROOT@', tmp))
        base = {'PATH': os.environ['PATH'], 'HOME': tmp, 'prefix_dir': tmp + '/prefix'}
        base.update(env)
        result = subprocess.run([SH, '-euc', '. "$1"; printf "%s" "${RCLOL_VANGUARD_LOG_DIR-unset}"',
                                 'sh', str(script)], env=base, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout.strip(), tmp

    def test_explicit_directory_is_created_and_exported(self):
        with tempfile.TemporaryDirectory(prefix='vanguard target ') as tmp:
            target = tmp + '/vg-logs'
            value, _ = self.run_block(self.BLOCK, RCLOL_VANGUARD_LOG_DIR=target)
            self.assertEqual(value, target)
            self.assertTrue(os.path.isdir(target))

    def test_logs_flag_picks_a_timestamped_directory_under_the_project_root(self):
        value, tmp = self.run_block(self.BLOCK, RCLOL_VANGUARD_LOGS='1')
        self.assertTrue(value.startswith(tmp + '/build/vanguard-logs/'), value)
        self.assertTrue(os.path.isdir(value))

    def test_nothing_happens_when_the_dump_is_off(self):
        value, tmp = self.run_block(self.BLOCK)
        self.assertEqual(value, 'unset')
        self.assertFalse(os.path.exists(tmp + '/build/vanguard-logs'))

    def test_tray_output_goes_to_tray_log_only_with_a_directory(self):
        self.assertIn('>>"$vanguard_log_dir/tray.log"', self.TRAY_BLOCK)
        self.assertIn('>/dev/null 2>&1 &', self.TRAY_BLOCK)

    def test_tray_prefers_an_interpreter_with_dbus_and_gi(self):
        self.assertIn("import dbus, gi", self.TRAY_BLOCK)
        self.assertIn('/usr/bin/python3', self.TRAY_BLOCK)

    def test_dumper_watches_the_launcher_and_never_signals(self):
        self.assertIn('vanguard-log-dump.py', self.DUMPER_BLOCK)
        self.assertIn('--watch-pid "$$"', self.DUMPER_BLOCK)
        self.assertIn('--prefix "$prefix_dir"', self.DUMPER_BLOCK)
        self.assertNotIn('kill', self.DUMPER_BLOCK)
        self.assertNotIn('pkill', self.DUMPER_BLOCK)


if __name__ == '__main__':
    unittest.main()