"""Package drift, signed sources and no local replacements for Strix."""
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

script=(Path(__file__).resolve().parents[1]/"strix/install-hardware").read_text()
stub=r"""#!/usr/bin/env bash
set -eu
case ${0##*/} in
    rpm)
        if [[ $1 == -qa ]]; then
            if [[ $CASE != replaced || ! -e $LAB/added ]]; then echo 'baseline-0:42-1.fc45'; fi
            if [[ -e $LAB/added ]]; then echo 'only-new-0:1-1.fc45'; fi
        elif [[ $2 == --qf ]]; then
            case ${!#} in
                NetworkManager) echo NetworkManager-wifi-1.58.1-3.fc45.x86_64 ;;
                linux-firmware) echo mt7xxx-firmware-20261124-1.fc45.noarch ;;
                gnutls) echo 3.8.13-3.fc45.x86_64 ;;
                *) exit 22 ;;
            esac
        else
            [[ $CASE == provided || $CASE == partial && $2 == mt7xxx-firmware ]]
        fi ;;
    dnf)
        echo "$*" >>"$LAB/calls"
        if [[ " $* " == *" repoquery "* ]]; then
            [[ $CASE != outage ]]
            if [[ $CASE == archive-all || ( $CASE == archive-wifi && $* == *NetworkManager-wifi-* ) ]]; then exit 0; fi
            if [[ $CASE == archive-tls && $* == *gnutls-*-3.8.13-* ]]; then exit 0; fi
            echo pkg
        else
            [[ $CASE != refused ]]
            touch "$LAB/added"
        fi ;;
    strix-check)
        [[ $1 == --image && $CASE != bad-radio ]]
        touch "$LAB/checked" ;;
esac
"""
for case in ("provided","latest","partial","archive-wifi","archive-tls","archive-all","outage","refused","replaced","bad-radio"):
    with TemporaryDirectory() as folder:
        lab=Path(folder)
        (lab/"calls").touch()
        (lab/"os-release").write_text("ID=fedora\nVARIANT_ID=coreos\n")
        (lab/"fixture").write_text(stub)
        (lab/"fixture").chmod(0o700)
        for command in ("dnf","rpm","strix-check"):
            (lab/command).symlink_to(lab/"fixture")
        tmp=script.replace("$EUID == 0","1 == 1").replace("/run/install-cockpit",folder+"/fixture")
        tmp=tmp.replace("/run/ostree-booted",folder+"/ostree").replace("/usr/lib/os-release",folder+"/os-release")
        tmp=tmp.replace("/usr/bin/strix-check",folder+"/strix-check")
        tmp=tmp.replace("/etc/systemd/system",folder+"/etc").replace("/usr/lib/systemd/system",folder+"/units")
        (lab/"units").mkdir()
        for unit in ("virtqemud","virtnetworkd","virtstoraged","virtnodedevd","virtlogd"):
            (lab/"units"/(unit+".socket")).touch()
        p=run(["bash","-c",tmp],text=True,capture_output=True,timeout=15,
              env=dict(LAB=folder,TMPDIR=folder,PATH=f"{folder}:/usr/bin:/bin",CASE=case))
        success=case not in ("outage","refused","replaced","bad-radio")
        assert (p.returncode==0)==success and (lab/"checked").exists()==success,(case,p)
        calls=(lab/"calls").read_text().splitlines()
        assert (not calls)==(case=="provided"),(case,calls)
        for line in calls:
            assert {"--repo=fedora","--repo=updates","--setopt=*.pkg_gpgcheck=True",
                    "--setopt=*.skip_if_unavailable=False","--setopt=install_weak_deps=False"} <= set(line.split())
            assert "--repo=updates-archive" not in line or (case.startswith("archive") and " install " in line)
            assert "vendor" not in line
        if case=="outage":
            assert len(calls)==1 and " repoquery " in calls[0] and not (lab/"added").exists()
        elif calls:
            install=calls[-1].split()
            needed={"NetworkManager-wifi-1.58.1-3.fc45.x86_64","wpa_supplicant","bluez",
                    "cockpit-machines","edk2-ovmf","gnutls-utils-3.8.13-3.fc45.x86_64",
                    "gnutls-dane-3.8.13-3.fc45.x86_64"}
            if case!="partial":needed.add("mt7xxx-firmware-20261124-1.fc45.noarch")
            assert set(install[install.index("install")+1:])==needed
            if case.startswith("archive"):
                names="NetworkManager-wifi"+(",mt7xxx-firmware,gnutls-utils,gnutls-dane" if case=="archive-all" else "")
                if case=="archive-tls":
                    names="gnutls-utils,gnutls-dane"
                assert {"--repo=updates-archive","--setopt=updates-archive.includepkgs="+names,
                        "--setopt=updates-archive.pkg_gpgcheck=True"}<=set(install)
        print("PASS Strix hardware",case)
