import threading

from stormify.fileutil import write_atomic


def test_many_writers_of_one_file_never_trip_over_each_other(tmp_path):
    """Several map pictures drawn at once often fetch the same tile; none may fail."""
    path = tmp_path / "tiles" / "6" / "15" / "23.png"
    errors = []

    def write(i):
        try:
            for _ in range(50):
                write_atomic(path, b"tile%d" % i)
        except Exception as e:  # pragma: no cover - the failure being tested for
            errors.append(e)

    threads = [threading.Thread(target=write, args=(i,)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert path.read_bytes().startswith(b"tile")
    assert [p.name for p in path.parent.iterdir()] == ["23.png"]  # no temp files left behind
