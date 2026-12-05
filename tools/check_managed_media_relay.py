"""Local, bounded authenticated coturn relay traffic acceptance.
Run as bench owner. Never print static or temporary credentials.
Does not start an app call or contact Meta.
"""
import argparse
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys
import time
import secrets

def check(data):
    if data.get("mode")!="managed":raise ValueError("Managed local relay required.")
    for tcp in (False,True):
        user=f"{int(time.time())+180}:onechat-install-{secrets.token_hex(6)}"
        password=base64.b64encode(hmac.new(data["secret"].encode(),user.encode(),hashlib.sha1).digest()).decode()
        cmd=["turnutils_uclient","-y","-c","-n","10","-m","2","-u",user,"-w",password,"-p","3478"]
        result=subprocess.run(cmd+(["-t"] if tcp else [])+[data["public_ip"]],
            text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=45)
        if result.returncode or not re.search(r"Total lost packets 0\s",result.stdout):
            raise ValueError("Authenticated relay traffic test failed.")
        print(("TCP" if tcp else "UDP")+" authenticated relay data: PASS (0 lost packets)")
if __name__=="__main__":
    try:
        with open("/etc/onechat-media/relay.json") as f:check(json.load(f))
    except (ValueError,OSError,KeyError,subprocess.TimeoutExpired):
        print("Relay traffic acceptance failed.",file=sys.stderr);sys.exit(1)
