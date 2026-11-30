"""Initialize the known Railway volume, then drop root before serving HTTP."""
import os
from pathlib import Path


def prepare_volume():
    if not hasattr(os,'geteuid') or os.geteuid()!=0:return
    import pwd
    user=pwd.getpwnam('conexia')
    volume=Path('/data')
    volume.mkdir(exist_ok=True)
    for folder in (volume,volume/'incoming',volume/'private'):
        folder.mkdir(exist_ok=True)
        if folder.is_symlink():raise ValueError('Volume directories must not be symlinks')
        os.chown(folder,user.pw_uid,user.pw_gid)
    os.chmod(volume/'private',0o700)
    db=Path(os.environ['DATABASE_PATH'])
    if db.parent.resolve()!=volume:raise ValueError('Container database must be directly under /data')
    for suffix in ('','-wal','-shm','.limits.sqlite3','.limits.sqlite3-wal','.limits.sqlite3-shm'):
        path=Path(str(db)+suffix)
        if path.is_symlink():raise ValueError('Database must not be a symlink')
        if path.exists():os.chown(path,user.pw_uid,user.pw_gid)
    os.setgroups([]);os.setgid(user.pw_gid);os.setuid(user.pw_uid)


if __name__=='__main__':
    prepare_volume()
    from production import main
    main()
