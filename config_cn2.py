import os
from mininet.log import info

def run(net):
    info('*** [CONFIG] Cấu hình Chi nhánh 2 (VLAN & Router-on-a-stick)...\n')
    CE2 = net['CE2']
    core1 = net['core1']
    core2 = net['core2']
    dist1 = net['dist1']
    dist2 = net['dist2']
    dist3 = net['dist3']
    acc1 = net['acc1']
    acc2 = net['acc2']
    acc3 = net['acc3']
    
    # 1. Cấu hình CE2 Router-on-a-stick
    # Chúng ta sử dụng CE2-eth1 nối với core1-eth1 làm cổng hoạt động chính.
    # CE2-eth2 nối với core2-eth1 sẽ đóng vai trò dự phòng nếu dùng bonding, 
    # nhưng Mininet OVS mặc định không STP cho L3 router, ta chỉ up cổng.
    CE2.cmd('ip link set CE2-eth1 up')
    CE2.cmd('ip link set CE2-eth2 up')
    
    # Tạo subinterfaces 802.1Q trên CE2-eth1
    CE2.cmd('ip link add link CE2-eth1 name CE2-eth1.10 type vlan id 10')
    CE2.cmd('ip link add link CE2-eth1 name CE2-eth1.20 type vlan id 20')
    CE2.cmd('ip link add link CE2-eth1 name CE2-eth1.30 type vlan id 30')
    
    # Tạo thêm subinterfaces trên eth2 cho redundancy nếu cần (chính sách L2)
    CE2.cmd('ip link add link CE2-eth2 name CE2-eth2.10 type vlan id 10')
    CE2.cmd('ip link add link CE2-eth2 name CE2-eth2.20 type vlan id 20')
    CE2.cmd('ip link add link CE2-eth2 name CE2-eth2.30 type vlan id 30')
    # Lưu ý: Cùng subnet IP thì Linux sẽ báo trùng, ta chỉ gán IP trên eth1 vì Mininet CE2 là router tĩnh.
    # Spanning-tree ở OVS sẽ tự block 1 đường nếu ta bridge. Ở router thì không.
    
    # Gán IP Default Gateway cho từng VLAN
    CE2.cmd('ip addr add 192.168.10.254/24 dev CE2-eth1.10')
    CE2.cmd('ip addr add 192.168.20.254/24 dev CE2-eth1.20')
    CE2.cmd('ip addr add 192.168.30.254/24 dev CE2-eth1.30')
    
    CE2.cmd('ip link set CE2-eth1.10 up')
    CE2.cmd('ip link set CE2-eth1.20 up')
    CE2.cmd('ip link set CE2-eth1.30 up')
    
    # Định tuyến CE2 qua mạng vòng VPLS
    CE2.cmd('ip route add 192.168.1.0/24 via 172.16.0.1 2>/dev/null')
    CE2.cmd('ip route add 192.168.100.0/24 via 172.16.0.3 2>/dev/null')
    CE2.cmd('ip route add 192.168.200.0/24 via 172.16.0.3 2>/dev/null')
    CE2.cmd('ip route add 192.168.210.0/24 via 172.16.0.3 2>/dev/null')

    # 2. Cấu hình Open vSwitch bằng ovs-vsctl
    def trunk(sw, port):
        sw.cmd(f'ovs-vsctl set port {port} vlan_mode=trunk trunks=10,20,30')

    def access(sw, port, vlan):
        sw.cmd(f'ovs-vsctl set port {port} tag={vlan}')

    # Core 1
    trunk(core1, 'core1-eth1') # -> CE2
    trunk(core1, 'core1-eth2') # -> Dist1
    trunk(core1, 'core1-eth3') # -> Dist2
    trunk(core1, 'core1-eth4') # -> Dist3

    # Core 2
    trunk(core2, 'core2-eth1') # -> CE2
    trunk(core2, 'core2-eth2') # -> Dist1
    trunk(core2, 'core2-eth3') # -> Dist2
    trunk(core2, 'core2-eth4') # -> Dist3
    
    # Distribution 1
    trunk(dist1, 'dist1-eth1') # -> Core1
    trunk(dist1, 'dist1-eth2') # -> Core2
    trunk(dist1, 'dist1-eth3') # -> Acc1
    trunk(dist1, 'dist1-eth4') # -> Acc2
    
    # Distribution 2
    trunk(dist2, 'dist2-eth1') # -> Core1
    trunk(dist2, 'dist2-eth2') # -> Core2
    trunk(dist2, 'dist2-eth3') # -> Acc1
    trunk(dist2, 'dist2-eth4') # -> Acc2
    trunk(dist2, 'dist2-eth5') # -> Acc3
    
    # Distribution 3
    trunk(dist3, 'dist3-eth1') # -> Core1
    trunk(dist3, 'dist3-eth2') # -> Core2
    trunk(dist3, 'dist3-eth3') # -> Acc3

    # Access 1
    trunk(acc1, 'acc1-eth1') # -> Dist1
    trunk(acc1, 'acc1-eth2') # -> Dist2
    access(acc1, 'acc1-eth3', 10) # -> admin1
    access(acc1, 'acc1-eth4', 10) # -> admin2
    
    # Access 2
    trunk(acc2, 'acc2-eth1') # -> Dist1
    trunk(acc2, 'acc2-eth2') # -> Dist2
    access(acc2, 'acc2-eth3', 20) # -> lab1
    access(acc2, 'acc2-eth4', 20) # -> lab2
    
    # Access 3
    trunk(acc3, 'acc3-eth1') # -> Dist2
    trunk(acc3, 'acc3-eth2') # -> Dist3
    access(acc3, 'acc3-eth3', 30) # -> guest1
    access(acc3, 'acc3-eth4', 30) # -> guest2
    import time
    info('*** ⌛ Chờ hội tụ VLAN & Spanning Tree (15s)...\n')
    time.sleep(15)
    
    info('*** ✅ CN2 hoàn tất.\n')
