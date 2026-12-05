"""One-command trusted administrator setup on a prepared Frappe bench.

Get the approved OneChat branch with bench first. Host privileges are needed
only for relay setup; every bench command runs as the non-root bench owner.
On migration this reuses the relay, never rotates secrets or restarts Meet.
"""
import argparse
import os
import json
from pathlib import Path
import pwd
import grp
import subprocess
import sys
import provision_media_relay as host

def call(*args,**kwargs):
    return subprocess.run(args,check=True,**kwargs)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bench",required=True,type=Path)
    p.add_argument("--site",required=True,type=host.valid_site)
    p.add_argument("--owner",required=True)
    p.add_argument("--bench-command",required=True,type=Path)
    p.add_argument("--node-bin",type=Path,help="Absolute directory containing the bench owner's node/yarn executables.")
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--public-ip",type=host.validate_ip)
    g.add_argument("--adopt-config",type=Path)
    p.add_argument("--enable-internal",action="store_true",help="After successful local relay data test, enable internal collaboration and calls for this site.")
    p.add_argument("--apply",action="store_true")
    a=p.parse_args()
    if os.geteuid()!=0:raise ValueError("Host administrator authorization required.")
    user=pwd.getpwnam(a.owner)
    if user.pw_uid==0:raise ValueError("Bench owner must not be root.")
    group=grp.getgrgid(user.pw_gid).gr_name
    bench=a.bench.resolve(strict=True)
    if not (bench/"apps/onechat/onechat").is_dir() or not (bench/"sites"/a.site/"site_config.json").is_file():
        raise ValueError("Prepared bench, OneChat checkout and target site required.")
    if not a.bench_command.is_absolute():raise ValueError("Specify the absolute Bench executable.")
    if a.node_bin and (not a.node_bin.is_absolute() or not (a.node_bin/"node").is_file()):
        raise ValueError("Invalid Node bin directory.")
    tools=Path(__file__).resolve().parent
    root_args=[sys.executable,str(tools/("adopt_media_relay.py" if a.adopt_config else "provision_media_relay.py")),"--site",a.site,"--group",group]
    root_args+=["--config",str(a.adopt_config)] if a.adopt_config else ["--public-ip",a.public_ip]
    if a.enable_internal and a.adopt_config:
        raise ValueError("External relay requires separate network acceptance before activation.")
    call(*root_args,*(["--apply"] if a.apply else []))
    if not a.apply:
        print("Plan: install if missing, migrate, build OneChat. No bench changes made.")
        return
    # Fixed argv, explicit cwd and login PATH; no shell interpolation or root bench.
    env_path=f"{user.pw_dir}/.local/bin:/usr/local/bin:/usr/bin:/bin"
    # If Bench uses NVM, choose the Node directory from the environment only
    # when explicitly supplied as an absolute path by the deployment operator.
    if a.node_bin:
        env_path=str(a.node_bin)+":"+env_path
    env=os.environ.copy();env["HOME"]=user.pw_dir
    def bench_cmd(*args,capture=False):
        return call("runuser","-u",a.owner,"--","env","PATH="+env_path,"HOME="+user.pw_dir,str(a.bench_command),*args,cwd=bench,env=env,text=True,stdout=subprocess.PIPE if capture else None)
    listing=bench_cmd("--site",a.site,"list-apps",capture=True).stdout
    if not any(line.split() and line.split()[0].lower()=="onechat" for line in listing.splitlines()):
        bench_cmd("--site",a.site,"install-app","onechat")
    bench_cmd("--site",a.site,"migrate")
    bench_cmd("build","--app","onechat")
    if a.enable_internal:
        state=json.loads(bench_cmd("--site",a.site,"execute","onechat.calling.deployment.internal_relay_preflight",capture=True).stdout.strip().splitlines()[-1])
        if state.get("source")!="host" or not state.get("configured") or not state.get("schema") or state.get("emergency_stop"):
            raise ValueError("Effective site configuration is not ready for managed activation.")
        call("runuser","-u",a.owner,"--",sys.executable,str(tools/"check_managed_media_relay.py"))
        # Keep an explicit emergency stop intact; this does not change it.
        bench_cmd("--site",a.site,"set-config","onechat_internal_collaboration_enabled","1","--parse")
        bench_cmd("--site",a.site,"set-config","onechat_internal_voice_enabled","1","--parse")
    print("Site setup complete. Restart the bench with its existing process manager and test in Settings. Real two-agent audio UAT remains required.")

if __name__=="__main__":
    try:main()
    except (ValueError,OSError,KeyError,subprocess.CalledProcessError):
        print("OneChat setup incomplete; check deployment output and existing service status.",file=sys.stderr);sys.exit(1)
