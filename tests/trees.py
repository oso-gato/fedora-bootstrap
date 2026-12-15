#!/usr/bin/env python3
import subprocess as sp, tempfile, os, time, json, runpy
from unittest.mock import patch
from pathlib import Path
BASE=Path(__file__).resolve().parent
tool=str(BASE.parent/'build-tree')
with tempfile.TemporaryDirectory() as temp:
    home=Path(temp)
    env={**os.environ, 'HOME':temp, 'SECRET_TEST':'secret'}
    env.pop('BUILD_TREE_LIMIT_MIB',None)
    src=home/'source'
    src2=home/'other'
    for path in (src,src2):
        sp.run(['git','init','-q',path],env=env,check=True)
    keep=src/'edit'
    keep.write_text('unsaved')
    root=home/'.codex-box/builds'
    def run(*args, fail=False):
        p=sp.run([tool,*args],env=env,capture_output=True,text=True)
        if (not p.returncode)!= (not fail):
            raise Exception(args,p.returncode,p.stdout,p.stderr)
        return p
    def cmd(script, job='j', lane='main', source=src):
        return ['--lane',lane,'run',job,source,'--','sh','-ec',script]
    def status():
        return json.loads(run('status').stdout)
    fresh=status()
    assert fresh==dict(enforcement="monitored",used_bytes=0,limit_bytes=10<<30,
                       poll_seconds=2,reserve_percent=10,idle_seconds=86400,
                       max_age_seconds=7*86400,jobs={})
    assert not root.parent.exists()
    run(*cmd('''
    test "$HOME" = /build
    test "$PWD" = /build
    test "$(cat /src/edit)" = unsaved
    test ! -e /src/.git/config
    test ! -e /run/host
    test "$(awk -F: 'NR>2 {gsub(" ","",$1);print $1}' /proc/net/dev)" = lo
    test "$(wc -l < /proc/net/route)" -le 1
    test ! -e /home
    test -z "${SECRET_TEST:-}"
    test "$(awk '/^CapEff/ {print $2}' /proc/self/status)" = 0000000000000000
    test "$(awk '/^Seccomp:/ {print $2}' /proc/self/status)" = 2
    command -v unshare
    if unshare -Ur true; then exit 9; fi
    python3 -c 'import threading; t=threading.Thread(target=lambda:None);t.start();t.join()'
    test ! -w /usr
    test ! -w /src/edit
    ! touch /src/test && ! touch /usr/test && ! touch /new-file
    touch /tmp/tmpfile
    echo warm > output
    '''))
    assert not (src/'test').exists()
    # Host reviews run with read-only source, cwd and system temp directories.
    # Only the role's disposable state can be used for scratch.
    review=sp.run([
        'bwrap','--unshare-all','--clearenv','--cap-drop','ALL',
        '--ro-bind','/usr','/usr','--symlink','usr/bin','/bin',
        '--symlink','usr/lib','/lib','--symlink','usr/lib64','/lib64',
        '--ro-bind','/etc','/etc','--proc','/proc','--dev','/dev',
        '--setenv','HOME','/home/test','--setenv','PATH','/usr/bin',
        '--bind',root.parent,'/home/test/.codex-box',
        '--ro-bind',src,'/checkout','--chdir','/checkout','--dir','/tmp',
        '--ro-bind',tool,'/runner','--remount-ro','/','--',
        '/runner','run','review','/checkout','--','touch','/build/ok'],
        text=True,capture_output=True,timeout=15)
    assert review.returncode==0 and (root/'review/main/ok').exists(),review.stderr
    run('finish','review')
    print('PASS host review from a read-only checkout with no system temp directory')
    run(*cmd('test "$(cat output)" = warm; test ! -f /tmp/tmpfile'))
    assert run(*cmd('exit 37'),fail=True).returncode == 37
    run(*cmd('true', source=src2),fail=True)
    run(*cmd('true', job='../foo'),fail=True)
    run(*cmd('true', lane='..'),fail=True)
    run(*cmd('true', source=home),fail=True)
    print('PASS isolation, dirty checkout, warm reuse, exit code, source and ID checks')
    job=root/'j'
    marker=job/'.build-tree'
    p=sp.Popen([tool,*cmd('touch ready; read done')],env=env,stdin=sp.PIPE)
    for _ in range(500):
        if (job/'main/ready').exists(): break
        time.sleep(.01)
    assert (job/'main/ready').exists()
    assert 'is running' in run(*cmd('true'),fail=True).stderr
    assert status()['jobs']['j']['state']=='running'
    run(*cmd('test ! -f output; mkdir private; chmod 000 private',lane='second'))
    assert 'is running' in run('finish','j',fail=True).stderr
    os.utime(marker,(1,1))
    run('gc')
    assert job.exists()
    p.communicate(b'finish\n',timeout=10)
    assert p.returncode == 0
    run('gc')
    assert job.exists()
    stamp=marker.stat()
    fresh=status()
    assert fresh['jobs']['j']['state']=='idle'
    assert fresh['jobs']['j']['expires_at']==int(stamp.st_mtime+86400)
    assert fresh['used_bytes']>=fresh['jobs']['j']['used_bytes']>0
    assert marker.stat().st_mtime_ns==stamp.st_mtime_ns
    print('PASS parallel lanes, exclusion, gc skips leased jobs, heartbeat')
    (job/'main/nested-link').symlink_to(src)
    (root/'foreign').symlink_to(src)
    (root/'unregistered').mkdir()
    os.utime(marker,(1,1))
    assert status()['jobs']['j']['state']=='expired' and job.exists()
    run('gc')
    assert not job.exists()
    print('PASS read-only status before first build, during activity, idle and expired')
    assert keep.read_text()=='unsaved'
    run('finish','foreign',fail=True)
    run('finish','unregistered',fail=True)
    assert keep.read_text()=='unsaved'
    run(*cmd('true'))
    meta=json.loads(marker.read_text())
    meta['created']=1
    marker.write_text(json.dumps(meta))
    run('gc')
    assert not job.exists()
    for action in ['finish','supersede','promote','cancel']:
        run(*cmd('mkdir vendor; touch vendor/artifact; chmod 0555 vendor'))
        run(action,'j')
        assert not job.exists()
        assert keep.read_text()=='unsaved'
    print('PASS idle and absolute TTL, retirement actions, no external/unregistered deletion')
    # A compiler unlinks a just-listed file. A failed du must trigger a
    # complete measurement, counting hard links once and ignoring symlink targets.
    run(*cmd('echo output > artifact; ln artifact another'))
    lane=job/'main'
    (lane/'link').symlink_to(src)
    lost=lane/'vanishing'
    lost.write_bytes(b'x'*16384)
    measure=runpy.run_path(tool)['usage']
    normal_stat=os.stat
    def unlink_before_stat(path,*args,**kwargs):
        if path==lost.name and kwargs.get('dir_fd') is not None:
            os.unlink(path,dir_fd=kwargs['dir_fd'])
        return normal_stat(path,*args,**kwargs)
    with patch('subprocess.run',return_value=sp.CompletedProcess(['du'],1)), \
         patch('os.stat',side_effect=unlink_before_stat):
        measured=measure(lane)
    assert not lost.exists() and measured==measure(lane)
    print('PASS disappearing compiler output, hard links and symlink accounting')

    # Even a same-device bind mount must not become part of scratch cleanup.
    outside=home/'outside'
    outside.mkdir()
    sentinel=outside/'keep'
    sentinel.write_text('untouched')
    (lane/'mounted').mkdir()
    sandbox='/test home'
    refusing=sp.run([
        'bwrap','--unshare-all','--clearenv','--cap-drop','ALL',
        '--ro-bind','/usr','/usr','--symlink','usr/lib','/lib',
        '--symlink','usr/lib64','/lib64','--proc','/proc','--dev','/dev',
        '--setenv','HOME',sandbox,'--setenv','PATH','/usr/bin',
        '--bind',home,sandbox,'--bind',outside,sandbox+'/.codex-box/builds/j/main/mounted',
        '--ro-bind',tool,'/runner','--','/runner','finish','j'],
        text=True,capture_output=True,timeout=10)
    assert refusing.returncode==1 and 'nested mounts' in refusing.stderr,refusing.stderr
    assert marker.exists() and sentinel.read_text()=='untouched'
    print('PASS same-filesystem mounts prevent cleanup before any deletion')

    # Check that neither a package's inaccessible directories nor a crash
    # halfway through retirement can wedge the whole role or change source.
    source_mode=src.stat().st_mode & 0o777
    src.chmod(0o500)
    run(*cmd('mkdir -p vendor/pkg; touch vendor/pkg/file; chmod 000 vendor/pkg vendor'))
    run(*cmd('test -e vendor/pkg/file && test -e another'))
    marker.rename(job/'.retiring')
    assert status()['jobs']['j']['state']=='retiring'
    (lane/'vendor').chmod(0o000)
    run(*cmd('test ! -e vendor && test ! -e another'))
    assert src.stat().st_mode & 0o777==0o500 and keep.read_text()=='unsaved'
    src.chmod(source_mode)
    broken=root/'incomplete'
    broken.mkdir()
    damaged=broken/'.build-tree'
    for data in ('{', 'null', '{"v":1,"job":"incomplete","created":1}'):
        damaged.write_text(data)
        run(*cmd('true'))
        run('finish','incomplete',fail=True)
        assert damaged.read_text()==data
    damaged.unlink()
    broken.rmdir()
    print('PASS unreadable output, interrupted retirement and invalid markers')

    meta=json.loads(marker.read_text())
    meta['created']=time.time()-7*24*3600+1
    marker.write_text(json.dumps(meta))
    assert 'age limit' in run(*cmd('sleep 10'),fail=True).stderr
    assert not job.exists()
    print('PASS absolute age stops a running task and reclaims its tree')

    # Simulate a worker disappearing before the final pressure check.
    run(*cmd('true',job='older'))
    run(*cmd('echo warm > output'))
    older=root/'older'
    old=time.time()-120
    os.utime(older/'.build-tree',(old,old))
    (older/'main/abandoned').write_bytes(b'z'*(1<<20))
    env['BUILD_TREE_LIMIT_MIB']='1'
    pressured=status()
    assert pressured['used_bytes']>pressured['limit_bytes']==1<<20 and older.exists()
    run('gc')
    assert not older.exists()
    run(*cmd('test "$(cat output)" = warm'))
    print('PASS pressure after restart reclaims the oldest idle tree first')
    run(*cmd('dd if=/dev/zero of=huge bs=1M count=3'),fail=True)
    assert not job.exists()
    assert 'budget' in run(*cmd('dd if=/dev/zero of=a bs=600K count=1; cp --reflink=never a b; sleep 20'),fail=True).stderr
    assert not job.exists()
    print('PASS per-file and aggregate usage guard, pressure reclamation')
