import os
from mininet.log import info

def run(net):
    info('*** [CONFIG] Cấu hình Chi nhánh 1 (Flat)...\n')
    CE1 = net['CE1']
    
    # CE1-eth1 IP assigned in topology.py (192.168.1.254)
    # Cấu hình qua mạng L2VPN VPLS (Metro Ethernet LAN: 172.16.0.0/24)
    CE1.cmd('ip route add 192.168.10.0/24 via 172.16.0.2 2>/dev/null')
    CE1.cmd('ip route add 192.168.20.0/24 via 172.16.0.2 2>/dev/null')
    CE1.cmd('ip route add 192.168.30.0/24 via 172.16.0.2 2>/dev/null')
    CE1.cmd('ip route add 192.168.100.0/24 via 172.16.0.3 2>/dev/null')
    CE1.cmd('ip route add 192.168.200.0/24 via 172.16.0.3 2>/dev/null')
    CE1.cmd('ip route add 192.168.210.0/24 via 172.16.0.3 2>/dev/null')
    
    info('*** ✅ CN1 hoàn tất.\n')
