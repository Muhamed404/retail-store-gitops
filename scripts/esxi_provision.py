#!/usr/bin/env python3
"""Build the lab VMs on a free ESXi without ovftool/vCenter.
Runs from your machine: generates one shell script (VM files + cloud-init via guestinfo) and runs it on the ESXi over SSH.
Needs: SSH enabled on ESXi, the Ubuntu cloud OVA already at /vmfs/volumes/<ds>/_images/noble.ova,
env ESXI_PASSWORD, python3 + pexpect. Usage: esxi_provision.py <pubkey-file> [vm ...]"""
import base64, os, sys, pexpect

HOST, DS, NET = "192.168.2.16", "datastore1", "VM Network"
GW, DNS, DOMAIN, ADMIN = "192.168.2.1", "192.168.2.53", "retail.internal", "devops"
VMS = {  # name: (ip, vcpu, ram_mb, disk_gb)  - same as wiki Details-Machines; vpn-01 already exists
    "dns-01": ("192.168.2.53", 1, 1024, 10), "ci-01": ("192.168.2.11", 4, 8192, 140),
    "dev-01": ("192.168.2.10", 4, 8192, 60), "liveflow-01": ("192.168.2.40", 2, 2048, 20),
    "stg-cp-01": ("192.168.2.20", 2, 4096, 40), "stg-wk-01": ("192.168.2.21", 4, 8192, 120),
    "prod-cp-01": ("192.168.2.30", 2, 4096, 40), "prod-wk-01": ("192.168.2.31", 4, 8192, 120),
}
b64 = lambda s: base64.b64encode(s.encode()).decode()
key = open(sys.argv[1]).read().strip()
only = sys.argv[2:] or list(VMS)
sh = [f"set -e; cd /vmfs/volumes/{DS}; I=_images",
      "[ -f $I/base.vmdk ] || { (cd $I && tar -xf noble.ova ubuntu-noble-24.04-cloudimg.vmdk && mv ubuntu-noble-24.04-cloudimg.vmdk src.vmdk && vmkfstools -i src.vmdk base.vmdk -d thin && rm src.vmdk); }"]
for n in only:
    ip, cpu, ram, disk = VMS[n]
    meta = f"""instance-id: {n}
local-hostname: {n}
network:
  version: 2
  ethernets:
    nic:
      match: {{name: "en*"}}
      addresses: [{ip}/24]
      routes: [{{to: default, via: {GW}}}]
      nameservers: {{addresses: [{GW if n == 'dns-01' else DNS + ', ' + GW}], search: [{DOMAIN}]}}
"""
    user = f"""#cloud-config
users:
  - name: {ADMIN}
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    ssh_authorized_keys: ["{key}"]
ssh_pwauth: false
package_update: true
packages: [open-vm-tools]
"""
    vmx = f""".encoding = "UTF-8"
config.version = "8"
virtualHW.version = "21"
displayName = "{n}"
guestOS = "ubuntu-64"
numvcpus = "{cpu}"
memSize = "{ram}"
scsi0.present = "TRUE"
scsi0.virtualDev = "pvscsi"
scsi0:0.present = "TRUE"
scsi0:0.fileName = "{n}.vmdk"
ethernet0.present = "TRUE"
ethernet0.virtualDev = "vmxnet3"
ethernet0.networkName = "{NET}"
ethernet0.addressType = "generated"
guestinfo.metadata = "{b64(meta)}"
guestinfo.metadata.encoding = "base64"
guestinfo.userdata = "{b64(user)}"
guestinfo.userdata.encoding = "base64"
disk.EnableUUID = "TRUE"
pciBridge0.present = "TRUE"
pciBridge4.present = "TRUE"
pciBridge4.virtualDev = "pcieRootPort"
pciBridge4.functions = "8"
pciBridge5.present = "TRUE"
pciBridge5.virtualDev = "pcieRootPort"
pciBridge5.functions = "8"
pciBridge6.present = "TRUE"
pciBridge6.virtualDev = "pcieRootPort"
pciBridge6.functions = "8"
pciBridge7.present = "TRUE"
pciBridge7.virtualDev = "pcieRootPort"
pciBridge7.functions = "8"
"""
    sh.append(f"""if [ -d {n} ]; then echo "{n}: exists, skipped"; else
mkdir {n} && vmkfstools -i $I/base.vmdk {n}/{n}.vmdk -d thin >/dev/null && vmkfstools -X {disk}G {n}/{n}.vmdk >/dev/null
cat > {n}/{n}.vmx <<'VMX'
{vmx}VMX
ID=$(vim-cmd solo/registervm /vmfs/volumes/{DS}/{n}/{n}.vmx); vim-cmd vmsvc/power.on $ID >/dev/null; echo "{n}: created (id $ID) on {ip}"; fi""")
c = pexpect.spawn("ssh", ["-o", "PubkeyAuthentication=no", f"root@{HOST}", "sh -s"], encoding="utf-8", timeout=1800)
c.expect("assword:"); c.sendline(os.environ["ESXI_PASSWORD"])
c.sendline("\n".join(sh) + "\nexit"); c.expect(pexpect.EOF); print(c.before)
