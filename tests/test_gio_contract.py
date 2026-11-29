from pathlib import PurePosixPath

from personal_file_manager.broker.gio import GioBackend


def test_gio_backend_uses_argument_array_without_shell():
    calls = []
    def runner(argv, **kwargs): calls.append((argv, kwargs))
    backend = GioBackend(runner)
    backend.copy(PurePosixPath("/tmp/a name"), PurePosixPath("/tmp/b name"))
    backend.move(PurePosixPath("/tmp/a"), PurePosixPath("/tmp/b"))
    backend.mkdir(PurePosixPath("/tmp/c")); backend.system_trash(PurePosixPath("/tmp/d"))
    assert calls[0][0] == ["gio", "copy", "/tmp/a name", "/tmp/b name"]
    assert all(call[1]["check"] and call[1]["capture_output"] for call in calls)
    assert [call[0][1] for call in calls] == ["copy", "move", "mkdir", "trash"]

