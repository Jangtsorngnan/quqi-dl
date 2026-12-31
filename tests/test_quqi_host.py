# -*- coding: utf-8 -*-
"""quqi_host.py 单元测试（仅使用标准库，不触碰真实用户目录）"""
import inspect
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "native-host"))
import quqi_host as q  # noqa: E402


class TestValidateDir(unittest.TestCase):
    def test_rejects_dangerous_paths(self):
        bad = [
            r"C:\Windows \Temp",
            r"C:\Windows.\Temp",
            r"C:\Windows\Temp",
            r"C:\Program Files\Common Files",
            r"C:\ProgramData",
            "C:\\",
            r"\\server\share",
            r"C:\foo\CON",
            r"C:\foo\a.txt:stream",
            r"C:\foo\trailing.",
            q.HERE,
            "",
            None,
        ]
        for path in bad:
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    q.validate_dir(path)

    def test_accepts_normal_dir(self):
        p = q.validate_dir(os.path.join(os.path.expanduser("~"), "Downloads"))
        self.assertTrue(os.path.isabs(p))


class TestValidateYoutubeUrl(unittest.TestCase):
    def test_normal_urls(self):
        cases = [
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10",
            "https://youtu.be/dQw4w9WgXcQ",
            "https://www.youtube.com/shorts/dQw4w9WgXcQ",
            "https://m.youtube.com/live/dQw4w9WgXcQ",
            "https://www.youtube.com/embed/dQw4w9WgXcQ",
        ]
        for url in cases:
            with self.subTest(url=url):
                self.assertEqual(q.validate_youtube_url(url), "https://www.youtube.com/watch?v=dQw4w9WgXcQ")

    def test_rejects_bad_urls(self):
        bad = [
            "https://example.com/",
            "https://www.youtube.com/",
            "https://www.youtube.com/watch?v=abc",
            "http://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "https://evil-youtube.com/watch?v=dQw4w9WgXcQ",
            "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
            "https://user:pass@youtube.com/watch?v=dQw4w9WgXcQ",
        ]
        for url in bad:
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    q.validate_youtube_url(url)


class TestConfigAndTemplates(unittest.TestCase):
    def test_safe_template(self):
        self.assertEqual(q.safe_template("../../evil.%(ext)s", "default"), "default")
        self.assertEqual(q.safe_template("/abs/path", "default"), "default")
        self.assertEqual(q.safe_template("%(title).200s.%(ext)s", "default"), "%(title).200s.%(ext)s")
        self.assertEqual(q.safe_template("%(uploader)s", "", allow_subdir=True), "%(uploader)s")

    def test_safe_proxy(self):
        self.assertEqual(q.safe_proxy("http://127.0.0.1:8080"), "http://127.0.0.1:8080")
        self.assertEqual(q.safe_proxy("not a url"), "")
        self.assertEqual(q.safe_proxy("javascript:alert(1)"), "")

    def test_ovd_settings_tolerates_broken_config(self):
        tmp = tempfile.mkdtemp(prefix="quqi_test_")
        cfg = os.path.join(tmp, "config.store.json")
        prefs = os.path.join(tmp, "preferences.store.json")
        with open(cfg, "w", encoding="utf-8-sig") as f:
            json.dump({"config": {"auth": None, "output": {"fileNameTemplate": "../../bad"}, "network": "x"}}, f)
        with open(prefs, "w", encoding="utf-8") as f:
            json.dump({"preferences": {"paths": None}}, f)
        old = (q.OVD_CONFIG, q.OVD_PREFS)
        q.OVD_CONFIG, q.OVD_PREFS = cfg, prefs
        try:
            s = q.effective_settings()
            self.assertEqual(s["fileNameTemplate"], q.safe_template(None, "%(title).200s-(%(height)sp%(fps).0d).%(ext)s"))
            self.assertEqual(s["audioFormat"], "mp3")
            self.assertEqual(s["container"], "mp4")
            self.assertFalse(s["useProxy"])
        finally:
            q.OVD_CONFIG, q.OVD_PREFS = old


class TestProgressAndCookie(unittest.TestCase):
    def test_parse_progress(self):
        tail = "\n".join([
            "[download] Destination: D:/Videos/测试-(1080p30).mp4",
            "QUQI| 12.5%|  2.30MiB/s| 00:45|downloading",
            "QUQI| 63.4%| 4.20MiB/s| 00:09|downloading",
        ])
        self.assertEqual(q.parse_progress(tail), {
            "percent": 63, "speed": "4.20MiB/s", "eta": "00:09", "stage": "downloading",
        })
        self.assertEqual(q.extract_title(tail), "测试-(1080p30)")

    def test_parse_progress_handles_na(self):
        tail = "QUQI| NA| NA| NA|postprocessing"
        prog = q.parse_progress(tail)
        self.assertEqual(prog["percent"], 100)
        self.assertEqual(prog["stage"], "postprocessing")

    def test_validate_cookie_text(self):
        good = "# Netscape HTTP Cookie File\r\n.youtube.com\tTRUE\t/\tTRUE\t0\tSID\tabc\r\n"
        self.assertEqual(q.validate_cookie_text(good), good.encode("utf-8"))
        with self.assertRaises(ValueError):
            q.validate_cookie_text("not a cookie file")
        with self.assertRaises(ValueError):
            q.validate_cookie_text("# Netscape HTTP Cookie File\r\n incompleted\trow\r\n")


class TestCookieRootAndTitle(unittest.TestCase):
    def test_cookie_default_in_program_root(self):
        tmp = tempfile.mkdtemp(prefix="quqi_root_")
        cfg = os.path.join(tmp, "config.json")
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump({"root": tmp, "cookieFile": ""}, f)
        old = q.CONFIG_FILE
        q.CONFIG_FILE = cfg
        try:
            s = q.effective_settings()
            expected = os.path.realpath(os.path.join(tmp, q.COOKIE_NAME))
            self.assertEqual(os.path.normcase(s["cookieFile"]), os.path.normcase(expected))
            self.assertEqual(os.path.normcase(q.canonical_cookie_path(s)), os.path.normcase(expected))
            # 固定文件名杜绝覆盖程序根内其他文件
            self.assertNotEqual(q.canonical_cookie_path(s), os.path.join(tmp, "install.py"))
            with self.assertRaises(ValueError):
                q.canonical_cookie_path(dict(s, cookieDir=q.HERE))
        finally:
            q.CONFIG_FILE = old

    def test_site_cookie_files_are_isolated_and_safe(self):
        tmp = tempfile.mkdtemp(prefix="quqi_sites_")
        cfg = os.path.join(tmp, "config.json")
        with open(cfg, "w", encoding="utf-8") as f:
            json.dump({"root": tmp, "cookieFile": ""}, f)
        old = q.CONFIG_FILE
        q.CONFIG_FILE = cfg
        try:
            s = q.effective_settings()
            a = q.canonical_cookie_path(s, "example.com_cookies.txt")
            b = q.canonical_cookie_path(s, "EXAMPLE.COM_cookies.txt")
            self.assertEqual(os.path.normcase(a), os.path.normcase(b))
            self.assertEqual(q.canonical_cookie_path(s, "youtube_cookies.txt"), q.canonical_cookie_path(s))
            self.assertEqual(q.canonical_cookie_path(s, ""), q.canonical_cookie_path(s))
            self.assertNotEqual(a, q.canonical_cookie_path(s))
            for bad in [".", "..", "../x_cookies.txt", "config.json", "a.txt:stream",
                        "CON.txt", "a" * 120 + "_cookies.txt", "site_cookies.txt/../x",
                        "abc_cookies.txt\n", "中文_cookies.txt"]:
                with self.assertRaises(ValueError, msg=bad):
                    q.canonical_cookie_path(s, bad)
            text = "# Netscape HTTP Cookie File\r\n.example.com\tTRUE\t/\tFALSE\t1900000000\tSID\tv\r\n"
            cancels = []
            orig_cancel = q.cancel_probe
            q.cancel_probe = lambda: cancels.append(1)
            try:
                self.assertEqual(q.handle_write({"text": text, "fileName": "example.com_cookies.txt"})["path"], a)
                self.assertEqual(q.handle_write({"text": text, "fileName": "EXAMPLE.COM_cookies.txt"})["path"], a)
                self.assertEqual(cancels, [], 'other sites must not cancel a YouTube probe')
                q.handle_write({"text": text})
                self.assertEqual(len(cancels), 1, 'YouTube cookie refresh invalidates probe')
            finally:
                q.cancel_probe = orig_cancel
            self.assertEqual(len([n for n in os.listdir(tmp) if n.endswith("_cookies.txt")]), 2)
        finally:
            q.CONFIG_FILE = old
            shutil.rmtree(tmp, ignore_errors=True)

    def test_title_fallback_never_unnamed(self):
        merger = '[Merger] Merging formats into "D:/Videos/测试视频-(1080p30).mp4"'
        dest = "[download] Destination: D:/Videos/旧文件-(1080p30).mp4.f137"
        self.assertEqual(q.extract_title(merger + "\n" + dest), "测试视频-(1080p30)")
        self.assertEqual(q.extract_title(dest), "旧文件-(1080p30)")
        failed = "ERROR: [youtube] LCTO6hd1odE: The page needs to be reloaded."
        self.assertEqual(q.extract_title(failed, ""), "YouTube 视频 · LCTO6hd1odE")
        job = {"title": "", "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "tail": failed}
        self.assertEqual(q.display_title(job), "YouTube 视频 · dQw4w9WgXcQ")
        self.assertEqual(q.display_title({"title": "", "url": "", "tail": ""}), "上次下载")
        self.assertNotIn("未命名视频", q.display_title(job))

    def test_ytdlp_and_env_guards(self):
        with open(os.path.join(ROOT, "native-host", "quqi_host.py"), encoding="utf-8") as f:
            src = f.read()
        self.assertIn("def ytdlp_version(", src)
        self.assertIn("if ver > best_ver:", src)
        self.assertIn('if key.upper() == "NODE_OPTIONS"', src)


class TestReliability(unittest.TestCase):
    def setUp(self):
        self.fake_ytdlp = os.path.join(ROOT, "native-host", "quqi_host.py")
        self.orig_find_ytdlp = q.find_ytdlp
        self.orig_find_deno = q.find_deno
        q.find_ytdlp = lambda: self.fake_ytdlp
        q.find_deno = lambda: None

    def tearDown(self):
        q.find_ytdlp = self.orig_find_ytdlp
        q.find_deno = self.orig_find_deno

    def test_resume_and_retry_flags(self):
        s = q.effective_settings()
        cmd = q.build_ytdlp_cmd(s, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", r"C:\tmp\j.cookies", r"D:\Videos", "cookies_and_download", "", False)
        self.assertIn("-c", cmd)
        self.assertIn("--no-keep-video", cmd)
        self.assertIn("bv*+ba/b", cmd)
        self.assertIn("-S", cmd)
        self.assertIn("vcodec:avc1,acodec:aac", cmd[cmd.index("-S") + 1])
        self.assertEqual(cmd[cmd.index("--retries") + 1], "10")
        self.assertEqual(cmd[cmd.index("--fragment-retries") + 1], "30")
        self.assertEqual(cmd[cmd.index("--extractor-retries") + 1], "3")
        self.assertIn("fragment:exp=1:20", cmd)
        self.assertIn("--throttled-rate", cmd)
        self.assertIn("--http-chunk-size", cmd)
        self.assertEqual(cmd[cmd.index("-N") + 1], str(min(4, s["maxConcurrency"])))
        self.assertNotIn("--js-runtimes", cmd)

    def test_quality_limit_and_deno(self):
        q.find_deno = lambda: r"C:\deno\deno.exe"
        s = q.effective_settings()
        cmd = q.build_ytdlp_cmd(s, "https://www.youtube.com/watch?v=dQw4w9WgXcQ", r"C:\tmp\j.cookies", r"D:\Videos", "cookies_and_download", "1080", False)
        self.assertIn("bv*[height<=1080]+ba/b[height<=1080]", cmd)
        self.assertEqual(cmd[cmd.index("--js-runtimes") + 1], "deno")

    def test_merge_cleanup_and_audio_fallback(self):
        s = q.effective_settings()
        orig_ffmpeg = q.find_ffmpeg
        try:
            q.find_ffmpeg = lambda: r"C:\ffmpeg\bin\ffmpeg.exe"
            cmd = q.build_ytdlp_cmd(s, "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                    r"C:\tmp\j.cookies", r"D:\Videos",
                                    "cookies_and_download", "1080", False)
            self.assertIn("bv*[height<=1080]+ba/b[height<=1080]", cmd)
            self.assertIn("--merge-output-format", cmd)
            self.assertIn("--no-keep-video", cmd)
            self.assertIn("--embed-thumbnail", cmd)
            self.assertNotIn("--no-part", cmd)  # 断点续传依赖 .part 文件
            audio = q.build_ytdlp_cmd(s, "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                      r"C:\tmp\j.cookies", r"D:\Videos",
                                      "cookies_and_download", "", True)
            self.assertIn("-x", audio)
            self.assertEqual(audio[audio.index("--audio-quality") + 1], "0")
            q.find_ffmpeg = lambda: None
            fallback = q.build_ytdlp_cmd(s, "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                         r"C:\tmp\j.cookies", r"D:\Videos",
                                         "cookies_and_download", "720", False)
            self.assertIn("b[height<=720]/best", fallback)
            self.assertNotIn("--merge-output-format", fallback)
        finally:
            q.find_ffmpeg = orig_ffmpeg

    def test_fatal_file_lock_not_retried_as_youtube_error(self):
        locked = "[youtube] [jsc:deno] Solving JS challenges using deno\nERROR: [WinError 5] 拒绝访问。: '.temp.mp4' -> '.mp4'"
        self.assertTrue(q.FATAL_ERROR_RE.search(locked))
        self.assertFalse(q.FATAL_ERROR_RE.search("[youtube] [jsc:deno] Solving JS challenges using deno\n[download] 100%"))

    def test_resume_job_reuses_partial_and_appends_log(self):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="quqi_resume_")
        saved = (q.JOBS_DIR, q.CURRENT_JOB, q.launch_ytdlp, q.process_times, q.effective_settings)
        calls = []
        try:
            q.JOBS_DIR = os.path.join(tmp, "jobs")
            q.CURRENT_JOB = os.path.join(q.JOBS_DIR, "current.json")
            os.makedirs(q.JOBS_DIR)
            cookie = os.path.join(q.JOBS_DIR, "1234567890123.cookies")
            log = os.path.join(q.JOBS_DIR, "1234567890123.log")
            with open(cookie, "wb") as f:
                f.write(b"# Netscape HTTP Cookie File\r\n")
            with open(log, "wb") as f:
                f.write(b"old log\n")
            q.launch_ytdlp = lambda cmd, log_path, output_dir, append=False: calls.append((cmd, append)) or type("P", (), {"pid": 12345})()
            q.process_times = lambda pid: ("running", 1000.0, None)
            q.effective_settings = lambda: {"root": tmp, "cookieDir": "", "cookieFile": "", "downloadDir": tmp}
            job = {
                "jobId": "1234567890123", "state": "running", "pid": 1, "createTime": 1,
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "title": "测试视频",
                "mode": "cookies_and_download", "quality": "720", "audioOnly": False,
                "settings": q.ovd_settings(), "resumes": 0, "cookieCopy": cookie,
                "downloadDir": tmp, "log": log, "start": 1,
            }
            job_path = os.path.join(q.JOBS_DIR, "1234567890123.json")
            q.atomic_write_json(job_path, job)
            resumes = q.resume_job(job, job_path)
            self.assertEqual(resumes, 1)
            self.assertEqual(len(calls), 1)
            cmd, append = calls[0]
            self.assertTrue(append)
            self.assertIn("-c", cmd)
            self.assertIn("bv*[height<=720]+ba/b[height<=720]", cmd)
            self.assertEqual(job["pid"], 12345)
        finally:
            q.JOBS_DIR, q.CURRENT_JOB, q.launch_ytdlp, q.process_times, q.effective_settings = saved
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)


class TestArchitectureHardening(unittest.TestCase):
    def test_exit_sentinel_and_classify_job(self):
        now = 1000.0
        job = {"pid": 99999, "createTime": now, "resumes": 0}
        self.assertEqual(q.attempt_exit_code("QUQI| 63%| 4MiB/s| 00:09|downloading\nQUQI|EXIT|0"), 0)
        self.assertEqual(q.attempt_exit_code("QUQI|EXIT|1"), 1)
        self.assertIsNone(q.attempt_exit_code("QUQI| 63%| 4MiB/s| 00:09|downloading"))
        # 退出码 0 是权威成功信号，忽略旧日志里的 ERROR
        self.assertEqual(q.classify_job(job, "unknown", None, None, "ERROR: old\nQUQI|EXIT|0"), "done")
        self.assertEqual(q.classify_job(job, "unknown", None, None, "QUQI|EXIT|1\nERROR: [WinError 5] 拒绝访问"), "failed")
        self.assertEqual(q.classify_job(job, "unknown", None, None, "QUQI|EXIT|1\nERROR: network reset"), "resume")
        self.assertEqual(q.classify_job(job, "running", now, None, ""), "running")
        self.assertEqual(q.classify_job(job, "unknown", None, None, ""), "resume")
        self.assertEqual(q.classify_job(dict(job, resumes=q.MAX_RESUMES), "unknown", None, None, ""), "failed")
        # PID 复用保护：创建时间差距大时不再认为进程存活
        self.assertFalse(q.same_process(job, "running", now + 100))

    def test_temp_isolation_flags(self):
        s = q.effective_settings()
        old = q.find_ytdlp
        q.find_ytdlp = lambda: os.path.join(ROOT, "native-host", "quqi_host.py")
        try:
            cmd = q.build_ytdlp_cmd(s, "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                                    r"C:\tmp\j.cookies", r"D:\Videos", "cookies_and_download",
                                    "", False, r"D:\Videos\.quqi-tmp\1798311970528")
            self.assertEqual(cmd[cmd.index("-P") + 1], "home:D:\\Videos")
            self.assertEqual(cmd[cmd.index("-P", cmd.index("-P") + 1) + 1],
                             "temp:D:\\Videos\\.quqi-tmp\\1798311970528")
            self.assertIn("--ignore-config", cmd)
        finally:
            q.find_ytdlp = old

    def test_cleanup_protects_active_job(self):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="quqi_clean_")
        saved = (q.JOBS_DIR, q.CURRENT_JOB)
        q.JOBS_DIR = os.path.join(tmp, "jobs")
        q.CURRENT_JOB = os.path.join(q.JOBS_DIR, "current.json")
        try:
            os.makedirs(q.JOBS_DIR)
            active = "1798311970528"
            stale = "1798311074921"
            q.atomic_write_json(q.CURRENT_JOB, {"jobId": active})
            q.atomic_write_json(os.path.join(q.JOBS_DIR, active + ".json"),
                                {"jobId": active, "state": "running", "pid": os.getpid(),
                                 "createTime": q.process_times(os.getpid())[1]})
            q.atomic_write_bytes(os.path.join(q.JOBS_DIR, active + ".cookies"), b"# Netscape HTTP Cookie File\r\n")
            stale_cookie = os.path.join(q.JOBS_DIR, stale + ".cookies")
            q.atomic_write_bytes(stale_cookie, b"# Netscape HTTP Cookie File\r\n")
            old = time.time() - 3600
            os.utime(stale_cookie, (old, old))
            q.cleanup_jobs()
            self.assertTrue(os.path.isfile(os.path.join(q.JOBS_DIR, active + ".cookies")))
            self.assertFalse(os.path.exists(os.path.join(q.JOBS_DIR, stale + ".cookies")))
        finally:
            q.JOBS_DIR, q.CURRENT_JOB = saved
            import shutil
            shutil.rmtree(tmp, ignore_errors=True)

    def test_download_new_url_does_not_resume_previous_video(self):
        import tempfile
        import shutil
        tmp = tempfile.mkdtemp(prefix="quqi_newurl_")
        keys = (
            "JOBS_DIR", "CURRENT_JOB", "acquire_lock", "release_lock", "current_job",
            "same_process", "attempt_tail", "attempt_exit_code", "cleanup_job_files",
            "cleanup_jobs", "job_temp_dir", "build_ytdlp_cmd", "launch_ytdlp",
            "process_times", "atomic_write_bytes", "atomic_write_json",
            "effective_settings", "canonical_cookie_path", "canonical_video_dir",
        )
        saved = tuple(getattr(q, k) for k in keys)
        old_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        new_url = "https://www.youtube.com/watch?v=LCTO6hd1odE"
        try:
            q.JOBS_DIR = os.path.join(tmp, "jobs")
            q.CURRENT_JOB = os.path.join(q.JOBS_DIR, "current.json")
            os.makedirs(q.JOBS_DIR)
            cookie_file = os.path.join(tmp, "youtube_cookies.txt")
            with open(cookie_file, "wb") as f:
                f.write(b"# Netscape HTTP Cookie File\r\n")
            old_job = {
                "jobId": "1234567890123", "state": "running", "pid": 1, "createTime": 1,
                "url": old_url, "title": "旧视频", "mode": "cookies_and_download",
                "quality": "", "audioOnly": False, "resumes": 0,
                "cookieCopy": os.path.join(q.JOBS_DIR, "1234567890123.cookies"),
                "downloadDir": tmp, "log": os.path.join(q.JOBS_DIR, "1234567890123.log"),
                "start": 1,
            }
            q.atomic_write_json(os.path.join(q.JOBS_DIR, "1234567890123.json"), old_job)
            q.atomic_write_json(q.CURRENT_JOB, {"jobId": "1234567890123"})
            launches = []
            q.acquire_lock = lambda: True
            q.release_lock = lambda: None
            q.cleanup_jobs = lambda: None
            q.cleanup_job_files = lambda job, terminal=False: None
            q.effective_settings = lambda cookie_dir="": {"root": tmp, "cookieDir": "", "cookieFile": "", "downloadDir": tmp}
            q.canonical_cookie_path = lambda settings: cookie_file
            q.canonical_video_dir = lambda settings, override=None: tmp
            q.same_process = lambda *a: False
            q.attempt_tail = lambda job: ""
            q.attempt_exit_code = lambda tail: None
            q.job_temp_dir = lambda out, jid: tmp
            q.build_ytdlp_cmd = lambda *a: ["yt-dlp", a[1]]
            def fake_write_bytes(path, data):
                with open(path, "wb") as f:
                    f.write(data)
            q.atomic_write_bytes = fake_write_bytes
            q.launch_ytdlp = lambda cmd, log_path, out, append=False: launches.append(cmd) or type("P", (), {"pid": 22222})()
            q.process_times = lambda pid: ("running", 1000.0, None)

            res = q.handle_download({"url": new_url})
            self.assertTrue(res["ok"])
            self.assertEqual(len(launches), 1)
            self.assertEqual(launches[0][1], new_url)
            self.assertNotEqual(res["jobId"], "1234567890123")
        finally:
            for k, v in zip(keys, saved):
                setattr(q, k, v)
            shutil.rmtree(tmp, ignore_errors=True)


    def test_probe_cmd_is_metadata_only_and_matches_download_format(self):
        orig = (q.find_ytdlp, q.find_ffmpeg, q.find_deno)
        try:
            q.find_ytdlp = lambda: r"C:\bin\yt-dlp.exe"
            q.find_ffmpeg = lambda: r"C:\bin\ffmpeg.exe"
            q.find_deno = lambda: ""
            s = q.effective_settings()
            url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
            dl = q.build_ytdlp_cmd(s, url, r"C:\tmp\j.cookies", r"D:\Videos", "cookies_and_download", "1080", False)
            pr = q.build_probe_cmd(s, url, r"C:\tmp\p.cookies", "1080", False)
            self.assertIn("--simulate", pr)
            self.assertIn("-J", pr)
            self.assertIn("--no-warnings", pr)
            self.assertEqual(pr[pr.index("--extractor-retries") + 1], "0")
            for forbidden in ("-P", "-o", "-c", "--progress-template", "--embed-thumbnail", "--add-metadata", "-N"):
                self.assertNotIn(forbidden, pr)
            self.assertEqual(pr[pr.index("-f") + 1], dl[dl.index("-f") + 1])
            self.assertEqual(pr[pr.index("-S") + 1], dl[dl.index("-S") + 1])
            self.assertEqual(pr[-1], url)
        finally:
            q.find_ytdlp, q.find_ffmpeg, q.find_deno = orig

    def test_parse_probe_result_classifies_ok_and_failures(self):
        tmp = tempfile.mkdtemp(prefix="quqi_probe_")
        saved = q.PROBES_DIR
        q.PROBES_DIR = tmp
        try:
            log = os.path.join(tmp, "probe.log")
            with open(log, "w", encoding="utf-8") as f:
                f.write(json.dumps({"title": "测试视频", "duration": 754, "availability": "public",
                                    "formats": [{"height": 720, "fps": 30}, {"height": 1080, "fps": 60}]}))
                f.write("\nQUQI|EXIT|0\n")
            r = q.parse_probe_result({"log": log, "videoId": "dQw4w9WgXcQ", "url": ""}, 0)
            self.assertEqual(r["code"], "OK")
            self.assertEqual(r["bestQuality"], "1080p60")
            self.assertEqual(r["duration"], 754)
            self.assertEqual(r["title"], "测试视频")
            with open(log, "w", encoding="utf-8") as f:
                f.write("ERROR: Sign in to confirm you are not a bot\nQUQI|EXIT|1\n")
            r = q.parse_probe_result({"log": log, "videoId": "dQw4w9WgXcQ", "url": ""}, 1)
            self.assertEqual(r["code"], "LOGIN_REQUIRED")
            r = q.parse_probe_result({"log": log, "videoId": "dQw4w9WgXcQ", "url": ""}, None)
            self.assertEqual(r["code"], "TIMEOUT")
            with open(log, "w", encoding="utf-8") as f:
                f.write(json.dumps({"title": "受限", "duration": 60, "availability": "needs_auth",
                                    "formats": [{"height": 720}]}) + "\nQUQI|EXIT|0\n")
            r = q.parse_probe_result({"log": log, "videoId": "dQw4w9WgXcQ", "url": ""}, 0)
            self.assertEqual(r["code"], "LOGIN_REQUIRED")
            with open(log, "w", encoding="utf-8") as f:
                f.write("ERROR: HTTP Error 429: Too Many Requests (login page)\nQUQI|EXIT|1\n")
            r = q.parse_probe_result({"log": log, "videoId": "dQw4w9WgXcQ", "url": ""}, 1)
            self.assertEqual(r["code"], "RATE_LIMITED")
        finally:
            q.PROBES_DIR = saved
            shutil.rmtree(tmp, ignore_errors=True)

    def test_probe_status_reads_sentinel_from_log_content(self):
        tmp = tempfile.mkdtemp(prefix="quqi_pstatus_")
        saved = (q.PROBES_DIR, q.PROBE_CURRENT, q.PROBE_LOCK, q.process_times)
        pid = "1798439900000"
        try:
            q.PROBES_DIR = tmp
            q.PROBE_CURRENT = os.path.join(tmp, "current.json")
            q.PROBE_LOCK = os.path.join(tmp, "probe.lock")
            log = os.path.join(tmp, pid + ".log")
            with open(log, "w", encoding="utf-8") as f:
                f.write("ERROR: Unable to download API page: [SSL: UNEXPECTED_EOF_WHILE_READING]\nQUQI|EXIT|1\n")
            q.atomic_write_json(q.PROBE_CURRENT, {
                "probeId": pid, "state": "probing", "pid": 99999, "createTime": 1,
                "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                "videoId": "dQw4w9WgXcQ", "log": log, "start": time.time(),
            })
            q.process_times = lambda pid: ("exited", 1, 1)
            self.assertEqual(q.handle_probe_status({"probeId": "other"})["state"], "stale")
            r = q.handle_probe_status({"probeId": pid, "videoId": "dQw4w9WgXcQ"})
            self.assertEqual(r["code"], "NETWORK", 'must classify from log content, not treat as timeout')
            self.assertFalse(os.path.exists(q.PROBE_CURRENT))
            self.assertFalse(os.path.exists(log))
            self.assertFalse(os.path.exists(q.PROBE_LOCK))
        finally:
            q.PROBES_DIR, q.PROBE_CURRENT, q.PROBE_LOCK, q.process_times = saved
            shutil.rmtree(tmp, ignore_errors=True)

    def test_probe_isolated_from_download_state(self):
        self.assertNotEqual(q.PROBES_DIR, q.JOBS_DIR)
        self.assertNotEqual(q.PROBE_LOCK, q.LOCK_FILE)
        self.assertNotEqual(q.PROBE_CURRENT, q.CURRENT_JOB)
        self.assertIn("cancel_probe()", inspect.getsource(q.handle_download))
        for action in ("probe", "probe_status", "probe_cancel"):
            self.assertIn('action == "%s"' % action, inspect.getsource(q.handle))


class TestResumeAndCancel(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp(prefix="quqi_rc_")
        self.saved = {k: getattr(q, k) for k in (
            "JOBS_DIR", "CURRENT_JOB", "LOCK_FILE", "TMP_DIR", "acquire_lock", "release_lock",
            "cancel_probe", "cleanup_jobs", "effective_settings", "canonical_cookie_path",
            "canonical_video_dir", "build_ytdlp_cmd", "launch_ytdlp", "process_times",
            "same_process", "kill_tree", "resume_job",
        )}
        q.JOBS_DIR = os.path.join(self.tmp, "jobs")
        q.CURRENT_JOB = os.path.join(q.JOBS_DIR, "current.json")
        q.LOCK_FILE = os.path.join(self.tmp, "download.lock")
        q.TMP_DIR = os.path.join(self.tmp, "tmp")
        os.makedirs(q.JOBS_DIR)
        os.makedirs(q.TMP_DIR)
        self.cookie_file = os.path.join(self.tmp, "youtube_cookies.txt")
        q.atomic_write_bytes(self.cookie_file, b"# Netscape HTTP Cookie File\r\n")
        self.url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        self.launches = []
        q.acquire_lock = lambda: True
        q.release_lock = lambda: None
        q.cancel_probe = lambda: None
        q.cleanup_jobs = lambda: None
        q.effective_settings = lambda cookie_dir="": {
            "root": self.tmp, "cookieDir": "", "cookieFile": self.cookie_file, "downloadDir": self.tmp,
        }
        q.canonical_cookie_path = lambda settings: self.cookie_file
        q.canonical_video_dir = lambda settings, override=None: self.tmp
        q.build_ytdlp_cmd = lambda *a: ["yt-dlp", a[1]]
        q.process_times = lambda pid: ("exited", 1, 1)
        q.same_process = lambda *a: False
        q.kill_tree = lambda item: True

        def fake_launch(cmd, log_path, out, append=False):
            self.launches.append((cmd, log_path, append))
            return type("P", (), {"pid": 33333})()

        q.launch_ytdlp = fake_launch

    def tearDown(self):
        import shutil
        for k, v in self.saved.items():
            setattr(q, k, v)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def make_job(self, state="failed", canceled=False, with_part=True):
        jid = "1798439900000"
        temp = os.path.join(q.TMP_DIR, jid)
        os.makedirs(temp, exist_ok=True)
        if with_part:
            with open(os.path.join(temp, "video.f133.mp4.part"), "wb") as f:
                f.write(b"123456")
        settings = q.effective_settings()
        job = {
            "jobId": jid, "state": state, "pid": 99999, "createTime": 1,
            "url": self.url, "title": "测试视频", "mode": "cookies_and_download",
            "quality": "", "audioOnly": False, "resumes": q.MAX_RESUMES,
            "settings": settings, "sig": q.format_signature(settings, "", False),
            "tempDir": temp,
            "cookieCopy": os.path.join(q.JOBS_DIR, jid + ".cookies"),
            "downloadDir": self.tmp, "log": os.path.join(q.JOBS_DIR, jid + ".log"),
            "start": 1, "canceled": canceled,
        }
        q.atomic_write_json(os.path.join(q.JOBS_DIR, jid + ".json"), job)
        q.atomic_write_json(q.CURRENT_JOB, {"jobId": jid})
        with open(job["log"], "wb") as f:
            f.write(b"QUQI| 42%| 1MiB/s| 00:10|downloading\n")
        return job, temp

    def test_failed_or_cancelled_retry_resumes_same_job_and_partial(self):
        job, temp = self.make_job(state="failed", canceled=True)
        r = q.handle_download({"url": self.url})
        self.assertTrue(r["ok"])
        self.assertEqual(r["jobId"], job["jobId"], "retry must reuse the failed job, not start over")
        self.assertEqual(r["resumed"], q.MAX_RESUMES + 1)
        self.assertEqual(len(self.launches), 1)
        self.assertTrue(self.launches[0][2], "log must append on resume")
        self.assertEqual(self.launches[0][1], job["log"])
        self.assertTrue(os.path.isfile(os.path.join(temp, "video.f133.mp4.part")))
        self.assertFalse(q.load_json(os.path.join(q.JOBS_DIR, job["jobId"] + ".json"))["canceled"])

    def test_cancel_keeps_partial_and_never_auto_resumes(self):
        job, temp = self.make_job(state="running")
        q.same_process = lambda *a: True
        r = q.handle_cancel({"jobId": job["jobId"]})
        self.assertTrue(r["ok"])
        self.assertTrue(r["canceled"])
        self.assertEqual(r["state"], "failed")
        self.assertTrue(os.path.isfile(os.path.join(temp, "video.f133.mp4.part")))
        self.assertEqual(q.classify_job({"cancelRequested": True}, "unknown", None, None, ""), "running")
        q.same_process = lambda *a: False
        self.assertEqual(q.classify_job({"cancelRequested": True}, "unknown", None, None, ""), "cancelled")
        # 状态轮询路径也不得复活已取消任务
        job["cancelRequested"] = True
        q.atomic_write_json(os.path.join(q.JOBS_DIR, job["jobId"] + ".json"), job)
        q.resume_job = lambda *a, **kw: self.fail("cancelled job must not auto-resume")
        self.assertTrue(q.handle_status()["canceled"])

    def test_cancel_done_sentinel_wins_and_cleans_temp(self):
        job, temp = self.make_job(state="running")
        with open(job["log"], "wb") as f:
            f.write(b"QUQI|EXIT|0\n")
        q.same_process = lambda *a: True
        r = q.handle_cancel()
        self.assertEqual(r["state"], "done")
        self.assertFalse(r["canceled"])
        self.assertFalse(os.path.isdir(temp), "successful download must clean its temp dir")

    def test_format_change_never_reuses_partial(self):
        job, _ = self.make_job(state="failed")
        r = q.handle_download({"url": self.url, "quality": "720"})
        self.assertNotEqual(r["jobId"], job["jobId"])
        self.assertEqual(len(self.launches), 1)

    def test_cancel_failure_rolls_back_and_status_kills_orphan(self):
        job, _ = self.make_job(state="running")
        q.same_process = lambda *a: True
        q.kill_tree = lambda item: False
        r = q.handle_cancel()
        self.assertFalse(r["ok"])
        cur = q.load_json(os.path.join(q.JOBS_DIR, job["jobId"] + ".json"))
        self.assertFalse(cur.get("cancelRequested"), "failed cancel must roll back")
        # 模拟 host 崩在落盘后、杀进程前：状态轮询复用 cancel 补杀
        cur["cancelRequested"] = True
        q.atomic_write_json(os.path.join(q.JOBS_DIR, job["jobId"] + ".json"), cur)
        killed = []
        q.kill_tree = lambda item: killed.append(item["jobId"]) or True
        s = q.handle_status()
        self.assertEqual(killed, [job["jobId"]])
        self.assertTrue(s["canceled"])

    def test_live_process_never_double_writes_partial(self):
        job, _ = self.make_job(state="failed")
        q.same_process = lambda *a: True
        r = q.handle_download({"url": self.url})
        self.assertNotEqual(r["jobId"], job["jobId"])
        self.assertEqual(len(self.launches), 1)

    def test_partial_detection_covers_subdir_and_fragments(self):
        job, temp = self.make_job(state="failed", with_part=False)
        sub = os.path.join(temp, "dir")
        os.makedirs(sub)
        with open(os.path.join(sub, "video.f133.mp4.part-Frag1"), "wb") as f:
            f.write(b"abc")
        self.assertTrue(q.has_partial_file(job))
        self.assertNotEqual(q.format_signature({"proxy": "http://a"}, "", False),
                            q.format_signature({"proxy": "http://b"}, "", False))


class TestIdentity(unittest.TestCase):
    def test_runtime_dir_is_ascii(self):
        # 纯 ASCII 运行目录，避免 bat 编码兼容问题
        self.assertTrue(not q.WORK_DIR or q.WORK_DIR.isascii())

    def test_origin_and_version(self):
        self.assertEqual(q.EXPECTED_ORIGIN, "chrome-extension://%s/" % q.EXT_ID)
        with open(os.path.join(ROOT, "extension", "manifest.json"), encoding="utf-8") as f:
            manifest = json.load(f)
        self.assertEqual(manifest["version"], q.HOST_VERSION)
        self.assertNotIn("downloads", manifest["permissions"])

    def test_process_times_self(self):
        state, created, code = q.process_times(os.getpid())
        self.assertEqual(state, "running")
        self.assertIsNone(code)
        self.assertIsNotNone(created)


if __name__ == "__main__":
    unittest.main()
