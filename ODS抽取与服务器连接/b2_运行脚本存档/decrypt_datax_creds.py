# -*- coding: utf-8 -*-
"""datax-web 2.1.2 数据源凭据解密（B2 直跑专用，B3 起废弃——凭据回归调度中心托管）。
算法实测：AESUtil = AES/ECB/PKCS5，密钥由 application.yml datasource.aes.key 作
SHA1PRNG 种子确定派生（等价 SHA1(SHA1(seed))[:16]，AES-128）。
用法：decrypt_datax_creds.py <job_id> <reader|writer>  → 写 creds.env（0600，不回显明文）。"""
import base64, hashlib, json, os, re, subprocess, sys

CONF = "/home/datax-web-2.1.2/modules/datax-admin/conf"
def main():
    jid, side = int(sys.argv[1]), sys.argv[2]
    yml = open(CONF + "/application.yml", encoding="utf-8", errors="replace").read()
    seed = re.search(r'aes:\s*[\r\n]+\s*key:\s*[\'"]?([^\s\'"#\r]+)', yml).group(1).encode()
    gv = dict(l.split("=", 1) for l in open(CONF + "/bootstrap.properties").read().splitlines() if "=" in l)
    env = dict(os.environ, MYSQL_PWD=gv["DB_PASSWORD"].strip())
    raw = subprocess.check_output(["mysql", "-h" + gv["DB_HOST"].strip(), "-P" + gv["DB_PORT"].strip(),
        "-u" + gv["DB_USERNAME"].strip(), "-r", "-N", "-B", gv["DB_DATABASE"].strip(),
        "-e", "SELECT REPLACE(REPLACE(job_json,'\n',''),'\t',' ') FROM job_info WHERE id=%d" % jid], env=env, text=True)
    par = json.loads(raw)["job"]["content"][0][side]["parameter"]
    def unpad(b):
        n = b[-1] if b else 0
        return b[:-n] if 1 <= n <= 16 and b[-n:] == bytes([n]) * n else b
    def dec(s, key):
        open("_c.bin", "wb").write(base64.b64decode(s))
        o = subprocess.run(["openssl", "enc", "-d", "-aes-128-ecb", "-K", key.hex(), "-nosalt", "-in", "_c.bin"], capture_output=True)
        return o.stdout if o.returncode == 0 else b""
    s1 = hashlib.sha1(seed).digest(); s2 = hashlib.sha1(s1).digest()
    def ok(t): return bool(t) and all(32 < b < 127 for b in t)
    key = next(c for c in [s2[:16], s1[:16], s2[:32]] if ok(unpad(dec(par["username"], c))))
    ru = unpad(dec(par["username"], key)).decode().replace("'", "'\''")
    rp = unpad(dec(par["password"], key)).decode().replace("'", "'\''")
    if os.path.exists("_c.bin"): os.remove("_c.bin")
    open("creds.env", "w").write("export RU='%s'\nexport RP='%s'\n" % (ru, rp))
    os.chmod("creds.env", 0o600)
    print("creds.env written")
if __name__ == "__main__":
    main()
