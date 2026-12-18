"""Pinned native Claude client for the private runner account. No npm, global install or model call."""
import base64
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile
import urllib.request

VERSION='2.1.348'
SRI='Iv4CYqkqq2qW5HaucNXZxc+iww//KiZqpgjoKRm/uT4NcXxSGJAdCUE5t2MCar7K9L5N+UuRb3G+L3Awvea9qQ=='
ARCHIVE='https://registry.npmjs.org/@anthropic-ai/claude-code-linux-x64/-/claude-code-linux-x64-'+VERSION+'.tgz'


def require(ok):
    if not ok:
        raise RuntimeError('Cannot verify the isolated Claude installation')


CLAUDE_HASH='4b9d91c439fe61367d06c797a894a59838b82b8b381425660361cf04cfcc5257'


def verified_claude(binary):
    try:
        if binary.resolve()!=binary or not binary.is_file():
            return False
        for item in (binary,binary.parent):
            stat=item.stat()
            if stat.st_uid!=os.getuid() or stat.st_mode & 0o022:
                return False
        with binary.open('rb') as src:
            digest=hashlib.sha256()
            while block:=src.read(1024*1024):
                digest.update(block)
            return digest.hexdigest()==CLAUDE_HASH
    except (AttributeError, OSError, RuntimeError):
        return False


def install(check_only=False):
    require(platform.system()=='Linux' and platform.machine()=='x86_64' and os.getuid()!=0)
    os.umask(0o077)
    root=Path.home()/'.local/share/runner-desk/notes-tools'
    folder=root/'node_modules/.bin'
    require(folder.resolve()==folder)
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(folder.stat().st_uid==os.getuid() and not folder.stat().st_mode & 0o022)
    dest=folder/'claude'
    if dest.is_file():
        require(verified_claude(dest))
        print('Claude CLI already installed. No change.')
        return
    require(not check_only and not dest.is_symlink())
    print('Installing verified Claude Code '+VERSION+' for this runner...',flush=True)
    with tempfile.TemporaryDirectory(dir=root) as temp:
        archive=Path(temp)/'client.tgz'
        digest=hashlib.sha512()
        with urllib.request.urlopen(ARCHIVE, timeout=60) as r, archive.open('xb') as out:
            require(r.geturl()==ARCHIVE)
            while chunk:=r.read(1024*1024):
                require(out.tell()+len(chunk)<=250*1024*1024)
                digest.update(chunk)
                out.write(chunk)
        require(digest.digest()==base64.b64decode(SRI))
        binary=Path(temp)/'claude'
        with tarfile.open(archive,mode='r:gz') as pkg:
            member=pkg.getmember('package/claude')
            require(member.isfile() and 0<member.size<=350*1024*1024)
            with pkg.extractfile(member) as src,binary.open('xb') as out:
                shutil.copyfileobj(src,out)
                require(out.tell()==member.size)
        binary.chmod(0o700)
        require(verified_claude(binary))
        env={'PATH':'/usr/local/bin:/usr/bin:/bin','HOME':temp,'CLAUDE_CONFIG_DIR':temp,'LANG':'C.UTF-8'}
        info=subprocess.run([binary,'--version'],cwd=temp,env=env,capture_output=True,text=True,timeout=20,check=True)
        require(info.stdout.strip().split()[0]==VERSION)
        os.link(binary,dest)
    print('Claude CLI installed.',flush=True)


if __name__=='__main__':
    import sys
    install('--check' in sys.argv)

