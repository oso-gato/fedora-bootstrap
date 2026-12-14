#!/usr/bin/env python3
import subprocess as sp, tempfile, os, time, json
from pathlib import Path
BASE=Path(__file__).resolve().parent
tool=str(BASE.parent/'build-tree')
with tempfile.TemporaryDirectory() as temp:
    home=Path(temp)
    env={**os.environ, 'HOME':temp, 'SECRET_TEST':'secret'}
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
    run(*cmd('test "$(cat output)" = warm; test ! -f /tmp/tmpfile'))
    assert run(*cmd('exit 37'),fail=True).returncode == 37
    run(*cmd('true', source=src2),fail=True)
    run(*cmd('true', job='../foo'),fail=True)
    run(*cmd('true', lane='..'),fail=True)
    run(*cmd('true', source=home),fail=True)
    print('PASS isolation, dirty checkout, warm reuse, exit code, source and ID checks')
    job=root/'j'
    marker=job/'.build-tree'
    p=sp.Popen([tool,*cmd('touch ready; sleep 1')],env=env)
    for _ in range(100):
        if (job/'main/ready').exists(): break
        time.sleep(.01)
    assert (job/'main/ready').exists()
    assert 'is running' in run(*cmd('true'),fail=True).stderr
    run(*cmd('test ! -f output',lane='second'))
    assert 'is running' in run('finish','j',fail=True).stderr
    os.utime(marker,(1,1))
    run('gc')
    assert job.exists()
    assert p.wait() == 0
    run('gc')
    assert job.exists()
    print('PASS parallel lanes, exclusion, gc skips leased jobs, heartbeat')
    (job/'main/nested-link').symlink_to(src)
    (root/'foreign').symlink_to(src)
    (root/'unregistered').mkdir()
    os.utime(marker,(1,1))
    run('gc')
    assert not job.exists()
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
    env['BUILD_TREE_LIMIT_MIB']='1'
    run(*cmd('dd if=/dev/zero of=huge bs=1M count=3'),fail=True)
    assert not job.exists()
    assert 'budget' in run(*cmd('dd if=/dev/zero of=a bs=600K count=1; cp --reflink=never a b; sleep 20'),fail=True).stderr
    assert not job.exists()
    print('PASS per-file and aggregate usage guard, pressure reclamation')
