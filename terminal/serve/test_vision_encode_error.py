"""A picture reader that dies in the middle of a picture used to answer only "the image could not be read: the vision
encoder stopped": the reason (a CUDA out-of-memory on a full card, a crash) is in its stderr, and now goes with the
message.  An "ERR ..." answer is the reader's own words and stays exactly as it was.

    python -m serve.test_vision_encode_error
"""
import io
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import serve.server as server

# the reader's stderr on the card that another program had filled (ggml's virtual-memory allocator, llama.cpp's default
# on CUDA 12.4+): ggml aborts, so the reader cannot print an answer of its own
VMM = ["strata-vision: model files loaded in 0.9 s",
       "strata-vision: warmed up at 1024 image tokens in 0.4 s",
       "CUDA error: out of memory",
       "  current device: 0, in function alloc at /data/split-pkg/llama.cpp/ggml/src/ggml-cuda/ggml-cuda.cu:588",
       "  cuMemCreate(&handle, reserve_size, &prop, 0)",
       "/data/split-pkg/llama.cpp/ggml/src/ggml-cuda/ggml-cuda.cu:108: CUDA error"]


def log_with(text):
    f = tempfile.NamedTemporaryFile("w+", suffix=".log", delete=False)
    f.write(text)
    f.flush()
    return f


class Message(unittest.TestCase):
    def test_an_err_answer_is_the_readers_own_words_unchanged(self):
        self.assertEqual(server.vision_encode_error("ERR the picture is over 4000 pixels wide\n"),
                         "the image could not be read: the picture is over 4000 pixels wide")

    def test_a_card_that_filled_up_is_named_with_the_way_out(self):
        f = log_with("\n".join(VMM) + "\n")
        self.addCleanup(lambda: (f.close(), Path(f.name).unlink()))
        m = server.vision_encode_error("", f, code=-6)
        self.assertIn("ran out of graphics memory", m)
        self.assertIn("CUDA error: out of memory", m)          # the reader's own line, so the reason is never a guess
        self.assertIn("--vision cpu", m)

    def test_a_crash_carries_its_exit_status_and_the_last_lines(self):
        f = log_with("loading the projector\nsome last words\n")
        self.addCleanup(lambda: (f.close(), Path(f.name).unlink()))
        m = server.vision_encode_error("", f, code=-6)
        self.assertIn("killed by signal 6", m)
        self.assertIn("some last words", m)

    def test_a_reader_that_said_nothing_keeps_the_old_sentence(self):
        self.assertEqual(server.vision_encode_error(""), "the image could not be read: the vision encoder stopped")

    def test_only_the_lines_of_this_start_are_read(self):
        f = log_with("CUDA error: out of memory\n")             # an earlier start's failure, in a log several starts share
        self.addCleanup(lambda: (f.close(), Path(f.name).unlink()))
        since = Path(f.name).stat().st_size
        with open(f.name, "a", encoding="utf-8") as more:
            more.write("the picture is too wide\n")
        m = server.vision_encode_error("", f, since=since)
        self.assertIn("the picture is too wide", m)
        self.assertNotIn("out of memory", m)

    def test_a_log_it_cannot_read_is_not_an_error_of_its_own(self):
        m = server.vision_encode_error("", SimpleNamespace(name="/no/such/file.log"), code=7)
        self.assertIn("exit code 7", m)


class Encode(unittest.TestCase):
    def vision(self, log):
        v = server.Vision.__new__(server.Vision)
        v.dir = Path(tempfile.mkdtemp(prefix="strata-vision-test-"))
        self.addCleanup(shutil.rmtree, v.dir, True)
        v.lock, v.cache, v.stopped = threading.Lock(), {}, False
        v.spawn = (["strata-vision"], log, None)
        v.log_since = 0
        v.proc = SimpleNamespace(stdin=io.StringIO(), stdout=SimpleNamespace(readline=lambda: ""),
                                 poll=lambda: -6, kill=lambda: None)
        return v

    def test_an_encoder_that_dies_mid_picture_says_why(self):
        f = log_with("\n".join(VMM) + "\n")
        self.addCleanup(lambda: (f.close(), Path(f.name).unlink()))
        v = self.vision(f)
        with mock.patch.object(server.Vision, "load", return_value=b""), \
                mock.patch.object(server.Vision, "normalize", return_value=b"png"):
            with self.assertRaises(ValueError) as cm:
                v.encode("x")
        self.assertIn("ran out of graphics memory", str(cm.exception))
        self.assertEqual(list(v.dir.glob("*.img")), [])         # the temporary image is removed


if __name__ == "__main__":
    unittest.main()
