#!/usr/bin/env python3
"""
==========================================================================
ĐỀ TÀI: THIẾT KẾ VÀ TRIỂN KHAI MẠNG METRO ETHERNET SỬ DỤNG MPLS
         CHO KẾT NỐI ĐA CHI NHÁNH DOANH NGHIỆP
==========================================================================
Sinh viên: Nguyễn Minh Hưng - MSSV: 52300199
GVHD: Lê Viết Thanh

Chạy: sudo python3 topology.py
Dọn:  sudo python3 topology.py --clean
"""

import os
import sys
import time
import subprocess

from mininet.net import Mininet
from mininet.node import Node, Host, OVSSwitch
from mininet.link import TCLink
from mininet.cli import CLI
from mininet.log import setLogLevel, info


# ============================================================================
#                         BẢNG ĐỊA CHỈ IP HẠ TẦNG
# ============================================================================
LOOPBACKS = {
    'PE1': '1.1.1.1',   'PE2': '2.2.2.2',   'PE3': '3.3.3.3',
    'P1':  '4.4.4.1',   'P2':  '4.4.4.2',
    'P3':  '4.4.4.3',   'P4':  '4.4.4.4',
}

P2P_LINKS = {
    # P-P Mesh Networks
    ('P1','P1-eth1','P2','P2-eth1'):   ('10.0.12.1/30','10.0.12.2/30'),
    ('P1','P1-eth2','P3','P3-eth1'):   ('10.0.13.1/30','10.0.13.2/30'),
    ('P1','P1-eth3','P4','P4-eth1'):   ('10.0.14.1/30','10.0.14.2/30'),
    ('P2','P2-eth2','P3','P3-eth2'):   ('10.0.23.1/30','10.0.23.2/30'),
    ('P2','P2-eth3','P4','P4-eth2'):   ('10.0.24.1/30','10.0.24.2/30'),
    ('P3','P3-eth3','P4','P4-eth3'):   ('10.0.34.1/30','10.0.34.2/30'),
    
    # PE-P Links (as per image)
    ('PE1','PE1-eth0','P1','P1-eth0'): ('10.0.51.1/30','10.0.51.2/30'),
    ('PE1','PE1-eth1','P3','P3-eth0'): ('10.0.53.1/30','10.0.53.2/30'),
    
    ('PE2','PE2-eth0','P3','P3-eth4'): ('10.0.63.1/30','10.0.63.2/30'),
    ('PE2','PE2-eth1','P4','P4-eth0'): ('10.0.64.1/30','10.0.64.2/30'),
    
    ('PE3','PE3-eth0','P2','P2-eth0'): ('10.0.72.1/30','10.0.72.2/30'),
    ('PE3','PE3-eth1','P4','P4-eth4'): ('10.0.74.1/30','10.0.74.2/30'),
}

# Metro Ethernet VPLS Subnet: 172.16.0.0/24. 
# Các CE sẽ chung 1 L2 Switch ảo do VPLS tạo ra, bỏ IP của PE.
CE_PE_LINKS = {
    ('CE1','CE1-eth0','PE1','PE1-eth2'): ('172.16.0.1/24', None),
    ('CE2','CE2-eth0','PE2','PE2-eth2'): ('172.16.0.2/24', None),
    ('CE3','CE3-eth0','PE3','PE3-eth2'): ('172.16.0.3/24', None),
}

# ============================================================================
#                               CLASSES
# ============================================================================
class LinuxRouter(Host):
    def config(self, **params):
        super().config(**params)
        self.cmd('sysctl -w net.ipv4.ip_forward=1')
        self.cmd('for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done')
    def terminate(self):
        self.cmd('sysctl -w net.ipv4.ip_forward=0')
        super().terminate()

class FRRouter(Node):
    def __init__(self, name, **kwargs):
        kwargs.setdefault('privateDirs', []).extend(['/var/run/frr', '/etc/frr'])
        super().__init__(name, **kwargs)

    def config(self, **params):
        super().config(**params)
        self.cmd('sysctl -w net.ipv4.ip_forward=1')
        self.cmd('for f in /proc/sys/net/ipv4/conf/*/rp_filter; do echo 0 > $f; done')
        self.cmd('sysctl -w net.mpls.platform_labels=100000')
        self.cmd('for i in /proc/sys/net/mpls/conf/*/input; do echo 1 > $i 2>/dev/null; done')

        d = f'/tmp/{self.name}'
        self.cmd(f'rm -rf {d} && mkdir -p {d} && chmod 777 {d}')
        cfg = f"hostname {self.name}\nlog file {d}/frr.log\nservice advanced-vty\n!\n"
        for dm in ['zebra','ospfd','ldpd']:
            with open(f'{d}/{dm}.conf','w') as f: f.write(cfg)
        self.cmd(f'chown -R frr:frr {d} 2>/dev/null')

        self.cmd(f'/usr/lib/frr/zebra -d -u frr -g frr -A 127.0.0.1 -f {d}/zebra.conf -i {d}/zebra.pid 2>/dev/null')
        time.sleep(0.5)
        self.cmd(f'/usr/lib/frr/ospfd -d -u frr -g frr -A 127.0.0.1 -f {d}/ospfd.conf -i {d}/ospfd.pid 2>/dev/null')
        time.sleep(0.3)
        self.cmd(f'/usr/lib/frr/ldpd  -d -u frr -g frr -A 127.0.0.1 -f {d}/ldpd.conf  -i {d}/ldpd.pid  2>/dev/null')
        time.sleep(0.3)

    def terminate(self):
        for dm in ['ldpd','ospfd','zebra']:
            self.cmd(f'kill $(cat /tmp/{self.name}/{dm}.pid 2>/dev/null) 2>/dev/null')
        super().terminate()


class MetroCLI(CLI):
    def do_mpls_labels(self, _):
        """Hiển thị bảng MPLS forwarding."""
        for n in ['PE1','PE2','PE3','P1','P2','P3','P4']:
            print(f'\n=== {n}: MPLS Routes ===')
            print(self.mn[n].cmd('ip -f mpls route show 2>/dev/null'))

    def do_ldp_neighbors(self, _):
        """Hiển thị LDP neighbors."""
        for n in ['PE1','PE2','PE3','P1','P2','P3','P4']:
            print(f'\n=== {n}: LDP Neighbors ===')
            try:
                out = self.mn[n].cmd(f'vtysh -c "show mpls ldp neighbor" 2>/dev/null || echo "N/A"')
                print(out)
            except Exception: print('  (Error)')

    def do_ospf_routes(self, _):
        """Hiển thị OSPF routes."""
        for n in ['PE1','PE2','PE3','P1','P2','P3','P4', 'CE3', 'spine1', 'spine2', 'leaf1', 'leaf2', 'leaf3', 'leaf4']:
            print(f'\n=== {n}: OSPF Neighbors ===')
            try:
                out = self.mn[n].cmd(f'vtysh -c "show ip ospf neighbor" 2>/dev/null || echo "N/A"')
                print(out)
            except Exception: print('  (Error)')

    def do_vpls_status(self, _):
        """Hiển thị trạng thái VPLS bridge trên PE."""
        for n in ['PE1','PE2','PE3']:
            print(f'\n=== {n}: Bridge VPLS ===')
            print(self.mn[n].cmd('brctl show br-vpls 2>/dev/null || echo "No bridge"'))

    def do_show_all(self, line):
        self.do_mpls_labels(line)
        self.do_ospf_routes(line)
        self.do_vpls_status(line)
        
    def do_config_cn1(self, line):
        import config_cn1
        config_cn1.run(self.mn)

    def do_config_cn2(self, line):
        import config_cn2
        config_cn2.run(self.mn)

    def do_config_cn3(self, line):
        import config_cn3
        config_cn3.run(self.mn)

    def do_config_backbone(self, line):
        import config_backbone
        config_backbone.run(self.mn)

    def do_config_all(self, line):
        """Chạy tất cả configs lần lượt."""
        self.do_config_cn1(line)
        self.do_config_cn2(line)
        self.do_config_cn3(line)
        self.do_config_backbone(line)

# ============================================================================
#                               TOPOLOGY
# ============================================================================
def build_topology():
    info('*** Dọn dẹp môi trường cũ...\n')
    subprocess.run(['sudo', 'mn', '-c'], capture_output=True)

    info('*** Nạp MPLS Kernel modules...\n')
    os.system('modprobe mpls_router 2>/dev/null')
    os.system('modprobe mpls_iptunnel 2>/dev/null')
    os.system('sysctl -w net.mpls.platform_labels=100000 2>/dev/null')

    net = Mininet(controller=None, link=TCLink, autoSetMacs=True)

    info('*** Tạo MPLS Backbone...\n')
    PE1 = net.addHost('PE1', cls=FRRouter, ip=None)
    PE2 = net.addHost('PE2', cls=FRRouter, ip=None)
    PE3 = net.addHost('PE3', cls=FRRouter, ip=None)
    P1  = net.addHost('P1',  cls=FRRouter, ip=None)
    P2  = net.addHost('P2',  cls=FRRouter, ip=None)
    P3  = net.addHost('P3',  cls=FRRouter, ip=None)
    P4  = net.addHost('P4',  cls=FRRouter, ip=None)

    info('*** Tạo CE routers...\n')
    CE1 = net.addHost('CE1', cls=LinuxRouter, ip=None)
    CE2 = net.addHost('CE2', cls=LinuxRouter, ip=None)
    CE3 = net.addHost('CE3', cls=FRRouter, ip=None)

    # --- CN1: Flat ---
    info('*** Tạo CN1...\n')
    sw1 = net.addSwitch('sw1', cls=OVSSwitch, failMode='standalone')
    sw2 = net.addSwitch('sw2', cls=OVSSwitch, failMode='standalone')
    h1 = net.addHost('host1', ip='192.168.1.1/24', defaultRoute='via 192.168.1.254')
    h2 = net.addHost('host2', ip='192.168.1.2/24', defaultRoute='via 192.168.1.254')
    h3 = net.addHost('host3', ip='192.168.1.3/24', defaultRoute='via 192.168.1.254')
    h4 = net.addHost('host4', ip='192.168.1.4/24', defaultRoute='via 192.168.1.254')

    # --- CN2: 3-Layer ---
    info('*** Tạo CN2...\n')
    # Thêm core2 theo đúng sơ đồ
    core1 = net.addSwitch('core1', cls=OVSSwitch, failMode='standalone')
    core2 = net.addSwitch('core2', cls=OVSSwitch, failMode='standalone')
    dist1 = net.addSwitch('dist1', cls=OVSSwitch, failMode='standalone')
    dist2 = net.addSwitch('dist2', cls=OVSSwitch, failMode='standalone')
    dist3 = net.addSwitch('dist3', cls=OVSSwitch, failMode='standalone')
    acc1  = net.addSwitch('acc1',  cls=OVSSwitch, failMode='standalone')
    acc2  = net.addSwitch('acc2',  cls=OVSSwitch, failMode='standalone')
    acc3  = net.addSwitch('acc3',  cls=OVSSwitch, failMode='standalone')

    admin1 = net.addHost('admin1', ip='192.168.10.1/24', defaultRoute='via 192.168.10.254')
    admin2 = net.addHost('admin2', ip='192.168.10.2/24', defaultRoute='via 192.168.10.254')
    lab1   = net.addHost('lab1',   ip='192.168.20.1/24', defaultRoute='via 192.168.20.254')
    lab2   = net.addHost('lab2',   ip='192.168.20.2/24', defaultRoute='via 192.168.20.254')
    guest1 = net.addHost('guest1', ip='192.168.30.1/24', defaultRoute='via 192.168.30.254')
    guest2 = net.addHost('guest2', ip='192.168.30.2/24', defaultRoute='via 192.168.30.254')

    # --- CN3: Leaf-Spine ---
    info('*** Tạo CN3...\n')
    spine1 = net.addHost('spine1', cls=FRRouter, ip=None)
    spine2 = net.addHost('spine2', cls=FRRouter, ip=None)
    leaf1  = net.addHost('leaf1',  cls=FRRouter, ip=None)
    leaf2  = net.addHost('leaf2',  cls=FRRouter, ip=None)
    leaf3  = net.addHost('leaf3',  cls=FRRouter, ip=None)
    leaf4  = net.addHost('leaf4',  cls=FRRouter, ip=None)
    web1 = net.addHost('web1', ip='192.168.100.1/24', defaultRoute='via 192.168.100.254')
    web2 = net.addHost('web2', ip='192.168.100.2/24', defaultRoute='via 192.168.100.254')
    dns1 = net.addHost('dns1', ip='192.168.200.1/24', defaultRoute='via 192.168.200.254')
    dns2 = net.addHost('dns2', ip='192.168.200.2/24', defaultRoute='via 192.168.200.254')
    db1  = net.addHost('db1',  ip='192.168.210.1/24', defaultRoute='via 192.168.210.254')
    db2  = net.addHost('db2',  ip='192.168.210.2/24', defaultRoute='via 192.168.210.254')

    # ==================================================================
    #                 2. KẾT NỐI VẬT LÝ (LINKS) LẠI THEO ẢNH
    # ==================================================================
    info('*** Nối MPLS Backbone...\n')
    # Khôi phục full mesh P1-4 & PE
    net.addLink(P1, P2, intfName1='P1-eth1', intfName2='P2-eth1', bw=1000)
    net.addLink(P1, P3, intfName1='P1-eth2', intfName2='P3-eth1', bw=1000)
    net.addLink(P1, P4, intfName1='P1-eth3', intfName2='P4-eth1', bw=1000)
    net.addLink(P2, P3, intfName1='P2-eth2', intfName2='P3-eth2', bw=1000)
    net.addLink(P2, P4, intfName1='P2-eth3', intfName2='P4-eth2', bw=1000)
    net.addLink(P3, P4, intfName1='P3-eth3', intfName2='P4-eth3', bw=1000)

    net.addLink(PE1, P1, intfName1='PE1-eth0', intfName2='P1-eth0', bw=1000)
    net.addLink(PE1, P3, intfName1='PE1-eth1', intfName2='P3-eth0', bw=1000)
    net.addLink(PE2, P3, intfName1='PE2-eth0', intfName2='P3-eth4', bw=1000)
    net.addLink(PE2, P4, intfName1='PE2-eth1', intfName2='P4-eth0', bw=1000)
    net.addLink(PE3, P2, intfName1='PE3-eth0', intfName2='P2-eth0', bw=1000)
    net.addLink(PE3, P4, intfName1='PE3-eth1', intfName2='P4-eth4', bw=1000)

    net.addLink(CE1, PE1, intfName1='CE1-eth0', intfName2='PE1-eth2', bw=500)
    net.addLink(CE2, PE2, intfName1='CE2-eth0', intfName2='PE2-eth2', bw=500)
    net.addLink(CE3, PE3, intfName1='CE3-eth0', intfName2='PE3-eth2', bw=500)

    info('*** Nối CN1...\n')
    # Theo ảnh CE1 nối Sw1, Sw1 nối Sw2 
    net.addLink(CE1, sw1, intfName1='CE1-eth1', intfName2='sw1-eth1', bw=1000)
    net.addLink(sw1, sw2, intfName1='sw1-eth2', intfName2='sw2-eth1', bw=1000)
    net.addLink(sw1, h1, intfName1='sw1-eth3', bw=1000)
    net.addLink(sw1, h2, intfName1='sw1-eth4', bw=1000)
    net.addLink(sw2, h3, intfName1='sw2-eth2', bw=1000)
    net.addLink(sw2, h4, intfName1='sw2-eth3', bw=1000)

    info('*** Nối CN2...\n')
    # Router-on-a-stick - Nối thẳng đa diện Core 
    net.addLink(CE2, core1, intfName1='CE2-eth1', intfName2='core1-eth1', bw=1000)
    net.addLink(CE2, core2, intfName1='CE2-eth2', intfName2='core2-eth1', bw=1000) # Dự phòng
    
    # Core to Dist
    net.addLink(core1, dist1, intfName1='core1-eth2', intfName2='dist1-eth1', bw=1000)
    net.addLink(core1, dist2, intfName1='core1-eth3', intfName2='dist2-eth1', bw=1000)
    net.addLink(core1, dist3, intfName1='core1-eth4', intfName2='dist3-eth1', bw=1000)
    net.addLink(core2, dist1, intfName1='core2-eth2', intfName2='dist1-eth2', bw=1000)
    net.addLink(core2, dist2, intfName1='core2-eth3', intfName2='dist2-eth2', bw=1000)
    net.addLink(core2, dist3, intfName1='core2-eth4', intfName2='dist3-eth2', bw=1000)
    
    # Dist to Acc (Full Mesh - Mỗi Dist nối tất cả Acc)
    net.addLink(dist1, acc1, intfName1='dist1-eth3', intfName2='acc1-eth1', bw=1000)
    net.addLink(dist1, acc2, intfName1='dist1-eth4', intfName2='acc2-eth1', bw=1000)
    net.addLink(dist1, acc3, intfName1='dist1-eth5', intfName2='acc3-eth5', bw=1000)
    net.addLink(dist2, acc1, intfName1='dist2-eth3', intfName2='acc1-eth2', bw=1000)
    net.addLink(dist2, acc2, intfName1='dist2-eth4', intfName2='acc2-eth2', bw=1000)
    net.addLink(dist2, acc3, intfName1='dist2-eth5', intfName2='acc3-eth1', bw=1000)
    net.addLink(dist3, acc1, intfName1='dist3-eth4', intfName2='acc1-eth5', bw=1000)
    net.addLink(dist3, acc2, intfName1='dist3-eth5', intfName2='acc2-eth5', bw=1000)
    net.addLink(dist3, acc3, intfName1='dist3-eth3', intfName2='acc3-eth2', bw=1000)
    
    # Hosts to Access
    net.addLink(admin1, acc1, intfName2='acc1-eth3', bw=1000)
    net.addLink(admin2, acc1, intfName2='acc1-eth4', bw=1000)
    net.addLink(lab1, acc2, intfName2='acc2-eth3', bw=1000)
    net.addLink(lab2, acc2, intfName2='acc2-eth4', bw=1000)
    net.addLink(guest1, acc3, intfName2='acc3-eth3', bw=1000)
    net.addLink(guest2, acc3, intfName2='acc3-eth4', bw=1000)

    info('*** Nối CN3...\n')
    # CE3 nôi 2 Spine
    net.addLink(CE3, spine1, intfName1='CE3-eth1', intfName2='spine1-eth0', bw=1000)
    net.addLink(CE3, spine2, intfName1='CE3-eth2', intfName2='spine2-eth0', bw=1000)
    # Spine nối 4 Leaf
    net.addLink(spine1, leaf1, intfName1='spine1-eth1', intfName2='leaf1-eth0', bw=1000)
    net.addLink(spine1, leaf2, intfName1='spine1-eth2', intfName2='leaf2-eth0', bw=1000)
    net.addLink(spine1, leaf3, intfName1='spine1-eth3', intfName2='leaf3-eth0', bw=1000)
    net.addLink(spine1, leaf4, intfName1='spine1-eth4', intfName2='leaf4-eth0', bw=1000)
    net.addLink(spine2, leaf1, intfName1='spine2-eth1', intfName2='leaf1-eth1', bw=1000)
    net.addLink(spine2, leaf2, intfName1='spine2-eth2', intfName2='leaf2-eth1', bw=1000)
    net.addLink(spine2, leaf3, intfName1='spine2-eth3', intfName2='leaf3-eth1', bw=1000)
    net.addLink(spine2, leaf4, intfName1='spine2-eth4', intfName2='leaf4-eth1', bw=1000)
    
    # Leaf nối hosts: Quy tụ các host cùng mạng vể chung 1 Switch Leaf!
    net.addLink(leaf1, web1, intfName2='web1-eth0', intfName1='leaf1-eth2', bw=1000)
    net.addLink(leaf1, web2, intfName2='web2-eth0', intfName1='leaf1-eth3', bw=1000)
    net.addLink(leaf2, dns1, intfName2='dns1-eth0', intfName1='leaf2-eth2', bw=1000)
    net.addLink(leaf2, dns2, intfName2='dns2-eth0', intfName1='leaf2-eth3', bw=1000)
    net.addLink(leaf3, db1 , intfName2='db1-eth0',  intfName1='leaf3-eth2', bw=1000)
    net.addLink(leaf3, db2 , intfName2='db2-eth0',  intfName1='leaf3-eth3', bw=1000)

    # ==================================================================
    #                 3. KHỞI CHẠY HẠ TẦNG (NO PROTOCOL YET)
    # ==================================================================
    info('*** Khởi động Mininet...\n')
    net.start()
    
    # Kích hoạt Spanning Tree cho các switch OVS ở CN2
    for sw in [core1, core2, dist1, dist2, dist3, acc1, acc2, acc3]:
        sw.cmd('ovs-vsctl set bridge {} stp_enable=true'.format(sw.name))

    # Cấu hình STP Priority để ép Core1 và Core2 làm Root Bridge
    core1.cmd('ovs-vsctl set bridge core1 other_config:stp-priority=4096')
    core2.cmd('ovs-vsctl set bridge core2 other_config:stp-priority=8192')

    info('*** ⌛ Chờ Spanning Tree (STP) hội tụ (15s)...\n')
    time.sleep(15)

    info('*** Gán IP cho MPLS Backbone & Links...\n')
    for name, lo_ip in LOOPBACKS.items():
        net[name].cmd(f'ip addr add {lo_ip}/32 dev lo')
        
    for (nA, iA, nB, iB), (ipA, ipB) in P2P_LINKS.items():
        net[nA].cmd(f'ip addr flush dev {iA}; ip addr add {ipA} dev {iA}; ip link set {iA} up mtu 1512')
        net[nB].cmd(f'ip addr flush dev {iB}; ip addr add {ipB} dev {iB}; ip link set {iB} up mtu 1512')

    for (cN, cI, pN, pI), (cIP, pIP) in CE_PE_LINKS.items():
        if cIP:
            net[cN].cmd(f'ip addr flush dev {cI}; ip addr add {cIP} dev {cI}; ip link set {cI} up mtu 1450')
        if pIP:
            net[pN].cmd(f'ip addr flush dev {pI}; ip addr add {pIP} dev {pI}; ip link set {pI} up mtu 1450')
        else:
            net[pN].cmd(f'ip addr flush dev {pI}; ip link set {pI} up mtu 1450')

    # Basic Subnets - CN1
    net['CE1'].cmd('ip addr flush dev CE1-eth1; ip addr add 192.168.1.254/24 dev CE1-eth1')
    net['CE1'].cmd('ip link set CE1-eth1 up')

    # Basic Subnets - CN3
    net['CE3'].cmd('ip addr add 10.3.0.1/30 dev CE3-eth1; ip link set CE3-eth1 up')
    net['CE3'].cmd('ip addr add 10.3.0.5/30 dev CE3-eth2; ip link set CE3-eth2 up')
    net['spine1'].cmd('ip addr add 10.3.0.2/30 dev spine1-eth0; ip link set spine1-eth0 up')
    net['spine2'].cmd('ip addr add 10.3.0.6/30 dev spine2-eth0; ip link set spine2-eth0 up')

    for sp, prefix, eths in [('spine1','10.3.1',['spine1-eth1','spine1-eth2','spine1-eth3','spine1-eth4']),
                              ('spine2','10.3.2',['spine2-eth1','spine2-eth2','spine2-eth3','spine2-eth4'])]:
        for idx, eth in enumerate(eths):
            ip = f'{prefix}.{idx*4+1}/30'
            net[sp].cmd(f'ip addr add {ip} dev {eth}; ip link set {eth} up')

    for lf, s1ip, s2ip, e0, e1 in [
        ('leaf1','10.3.1.2/30','10.3.2.2/30','leaf1-eth0','leaf1-eth1'),
        ('leaf2','10.3.1.6/30','10.3.2.6/30','leaf2-eth0','leaf2-eth1'),
        ('leaf3','10.3.1.10/30','10.3.2.10/30','leaf3-eth0','leaf3-eth1'),
        ('leaf4','10.3.1.14/30','10.3.2.14/30','leaf4-eth0','leaf4-eth1'),
    ]:
        net[lf].cmd(f'ip addr add {s1ip} dev {e0}; ip link set {e0} up')
        net[lf].cmd(f'ip addr add {s2ip} dev {e1}; ip link set {e1} up')

    # Bridging at Leafs for their respective servers
    for lf, net_gw, ports in [
        ('leaf1', '192.168.100.254/24', ['leaf1-eth2', 'leaf1-eth3']),
        ('leaf2', '192.168.200.254/24', ['leaf2-eth2', 'leaf2-eth3']),
        ('leaf3', '192.168.210.254/24', ['leaf3-eth2', 'leaf3-eth3']),
    ]:
        net[lf].cmd('ip link add name br0 type bridge; ip link set br0 up')
        for e in ports:
            net[lf].cmd(f'ip link set {e} master br0')
        net[lf].cmd(f'ip addr add {net_gw} dev br0')

    info('\n' + '='*60 + '\n')
    info('  HẠ TẦNG MẠNG ĐÃ SẴN SÀNG! (CHƯA CẤU HÌNH GIAO THỨC)\n')
    info('='*60 + '\n')
    info('  📌 HƯỚNG DẪN: Chạy các lệnh cấu hình theo thứ tự:\n')
    info('    mininet> config_cn1       # Cấu hình Branch 1 (Flat)\n')
    info('    mininet> config_cn2       # Cấu hình Branch 2 (VLANs & Router On A Stick)\n')
    info('    mininet> config_cn3       # Cấu hình Branch 3 (OSPF Nội bộ)\n')
    info('    mininet> config_backbone  # Cấu hình Backbone (LDP, OSPF Underlay, VPLS, Static Routes)\n')
    info('\n  HOẶC CHẠY TOÀN BỘ:\n')
    info('    mininet> config_all\n')
    info('='*60 + '\n')
    
    return net


def cleanup():
    info('*** Dọn dẹp hệ thống...\n')
    os.system('sudo killall -9 zebra ospfd ldpd 2>/dev/null')
    os.system('sudo mn -c 2>/dev/null')
    for name in ['PE1','PE2','PE3','P1','P2','P3','P4','CE1','CE2','CE3',
                 'spine1','spine2','leaf1','leaf2','leaf3','leaf4']:
        os.system(f'rm -rf /tmp/{name}')
    info('*** Đã dọn dẹp xong!\n')


def run():
    net = build_topology()
    MetroCLI(net)
    net.stop()
    cleanup()


if __name__ == '__main__':
    setLogLevel('info')
    if '--clean' in sys.argv or '-c' in sys.argv:
        cleanup()
        sys.exit(0)

    if os.geteuid() != 0:
        print('⚠ Khởi chạy với quyền ROOT: sudo python3 topology.py')
        sys.exit(1)

    cleanup()
    run()
