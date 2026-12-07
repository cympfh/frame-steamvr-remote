"""起動待ちスクリプトと、install.sh が書く systemd ユニットのテスト。SteamVR にはつながない。"""
import os
import stat
import subprocess
import tempfile
import textwrap
import time
import unittest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SCRIPT = os.path.join(ROOT, "frame", "wait-for-steamvr.sh")
INSTALL = os.path.join(ROOT, "install.sh")


def _write(path, body):
    with open(path, "w", encoding="utf-8") as f:
        f.write(body)
    os.chmod(path, 0o755)


class WaitScriptTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fsr-wait-")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        _write(os.path.join(self.bin, "systemctl"), textwrap.dedent("""\
            #!/bin/bash
            echo "systemctl $*" >> "$FSR_TEST_LOG"
            [ -n "${FSR_SYS_SLEEP:-}" ] && sleep "$FSR_SYS_SLEEP"
            if [ "${1:-}" = "--user" ] && [ "${2:-}" = "is-active" ]; then
                f="$FSR_TEST_DIR/sys.count"
                n=0
                [ -f "$f" ] && n=$(cat "$f")
                n=$((n + 1))
                echo "$n" > "$f"
                [ "$n" -ge "${FSR_SYS_READY_ON:-1}" ]
                exit $?
            fi
            exit 0
        """))
        _write(os.path.join(self.bin, "pgrep"), textwrap.dedent("""\
            #!/bin/bash
            echo "pgrep $*" >> "$FSR_TEST_LOG"
            case " $* " in
                *" vrwebhelper "*|*" vrwebhelper.sh "*|*" [v]rwebhelper "*) ;;
                *) exit 1 ;;
            esac
            f="$FSR_TEST_DIR/pg.count"
            n=0
            [ -f "$f" ] && n=$(cat "$f")
            n=$((n + 1))
            echo "$n" > "$f"
            [ "$n" -ge "${FSR_PG_READY_ON:-1}" ]
            exit $?
        """))
        self.log = os.path.join(self.tmp, "log")
        self.env = os.environ.copy()
        self.env["PATH"] = self.bin + os.pathsep + self.env.get("PATH", "")
        self.env["FSR_TEST_LOG"] = self.log
        self.env["FSR_TEST_DIR"] = self.tmp
        self.env["FSR_STEAMVR_WAIT_SEC"] = "3"
        self.env["FSR_SYS_READY_ON"] = "1"
        self.env["FSR_PG_READY_ON"] = "1"

    def _read_log(self):
        with open(self.log, encoding="utf-8") as f:
            return f.read()

    def _run(self, **env):
        merged = dict(self.env)
        merged.update(env)
        return subprocess.run([SCRIPT], env=merged, capture_output=True, text=True, timeout=10)

    def test_exits_when_both_are_already_up(self):
        r = self._run()
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self._read_log()
        self.assertIn("systemctl --user is-active --quiet steamvr.service", log)
        self.assertIn("pgrep -x vrwebhelper", log)

    def test_waits_until_vrwebhelper_exists(self):
        # systemctl は最初から成功。vrwebhelper は 1 回目の pgrep -x では見つからず、次の巡で見つかる。
        r = self._run(FSR_PG_READY_ON="2")
        self.assertEqual(r.returncode, 0, r.stderr)
        log = self._read_log()
        self.assertGreaterEqual(log.count("pgrep -x vrwebhelper"), 2)
        self.assertNotIn("pgrep -f", log)
        self.assertNotIn("vrwebhelper.sh", log)
        self.assertGreaterEqual(log.count("is-active"), 2)

    def test_stops_at_deadline_not_after_extra_sleeps(self):
        # 確認に 0.6 秒かかる。回数で 2 回寝ると 3 秒を超える。期限 2 秒なら、過ぎたあとは寝ない。
        started = time.monotonic()
        r = self._run(FSR_STEAMVR_WAIT_SEC="2", FSR_SYS_READY_ON="99", FSR_SYS_SLEEP="0.6")
        elapsed = time.monotonic() - started
        self.assertEqual(r.returncode, 1, r.stderr)
        self.assertGreater(elapsed, 1.5)
        self.assertLess(elapsed, 2.9)
        self.assertLessEqual(self._read_log().count("is-active"), 3)

    def test_does_not_succeed_when_only_vrwebhelper_is_up(self):
        r = self._run(FSR_STEAMVR_WAIT_SEC="1", FSR_SYS_READY_ON="99")
        self.assertEqual(r.returncode, 1)
        log = self._read_log()
        self.assertIn("is-active", log)
        self.assertNotIn("pgrep", log)
        self.assertIn("vrwebhelper", r.stderr)

    def test_times_out_immediately_when_limit_is_zero(self):
        r = self._run(FSR_STEAMVR_WAIT_SEC="0", FSR_SYS_READY_ON="99")
        self.assertEqual(r.returncode, 1)
        self.assertIn("vrwebhelper", r.stderr)
        self.assertFalse(os.path.exists(self.log))


class InstallUnitTest(unittest.TestCase):
    def test_install_writes_requisite_and_wait_script(self):
        home = tempfile.mkdtemp(prefix="fsr-install-")
        env = os.environ.copy()
        env["HOME"] = home
        env["FSR_NO_SYSTEMCTL"] = "1"
        env.pop("XDG_CONFIG_HOME", None)
        env.pop("XDG_CACHE_HOME", None)
        r = subprocess.run(["bash", INSTALL], env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr + r.stdout)
        unit_path = os.path.join(home, ".config/systemd/user/frame-steamvr-remote-overlay.service")
        with open(unit_path, encoding="utf-8") as f:
            unit = f.read()
        self.assertIn("After=steamvr.service\n", unit)
        self.assertIn("PartOf=steamvr.service\n", unit)
        self.assertIn("Requisite=steamvr.service\n", unit)
        self.assertIn("WantedBy=steamvr.service\n", unit)
        self.assertIn("StartLimitIntervalSec=600\n", unit)
        self.assertIn("StartLimitBurst=5\n", unit)
        self.assertIn("TimeoutStartSec=120\n", unit)
        self.assertIn("ExecStartPre=%h/.local/opt/frame-steamvr-remote/wait-for-steamvr.sh\n", unit)
        self.assertIn("ExecStart=%h/.local/bin/frame-steamvr-remote overlay\n", unit)
        self.assertIn("Restart=always\n", unit)
        directives = "\n".join(
            line for line in unit.splitlines() if line.strip() and not line.lstrip().startswith("#")
        )
        for banned in ("Before=", "RequiredBy=", "Requires=", "BindsTo=", "Upholds=", "PropagatesStopTo="):
            self.assertNotIn(banned, directives)
        self.assertEqual(directives.count("WantedBy="), 1)
        script = os.path.join(home, ".local/opt/frame-steamvr-remote/wait-for-steamvr.sh")
        self.assertTrue(os.path.isfile(script))
        self.assertTrue(os.stat(script).st_mode & stat.S_IXUSR)
        with open(script, encoding="utf-8") as f:
            body = f.read()
        self.assertIn("FSR_STEAMVR_WAIT_SEC:-60", body)
        self.assertIn("pgrep -x vrwebhelper", body)
        self.assertNotIn("pgrep -f", body)
        self.assertIn("steamvr.service", body)
        self.assertIn("vrwebhelper", body)
