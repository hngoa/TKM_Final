import time
from mininet.log import info

def frr_config(node, commands):
    """Bơm cấu hình vtysh cho một node FRRouter."""
    tmp_file = f'/tmp/{node.name}/_apply_cn3.cfg'
    real_cmds = commands.replace('\\n', '\n')
    full_cfg = f"configure terminal\n{real_cmds}\nend\nwrite memory\n"
    with open(tmp_file, 'w') as f:
        f.write(full_cfg)
    node.cmd(f'vtysh < {tmp_file} 2>/dev/null')
    time.sleep(0.2)

def run(net):
    info('*** [CONFIG] Cấu hình Chi nhánh 3 (OSPF Nội bộ)...\n')
    
    # Trong CN3, các Node: CE3, spine1, spine2, leaf1, leaf2, leaf3 đều là FRRouter
    
    # Ép kiểu Point-to-Point cho toàn bộ kết nối Spine-Leaf để hội tụ tức thời (bỏ DR/BDR delay)
    for name in ['CE3', 'spine1', 'spine2', 'leaf1', 'leaf2', 'leaf3', 'leaf4']:
        node = net[name]
        p2p_cfg = ""
        for intf in node.intfList():
            if intf.name != 'lo' and intf.name != 'br0' and intf.name != 'CE3-eth0':
                p2p_cfg += f"interface {intf.name}\\n ip ospf network point-to-point\\nexit\\n"
        if p2p_cfg:
            frr_config(node, p2p_cfg)
    
    
    # Hàm ép route tĩnh bằng Linux Kernel, chống lỗi văng do Card mạng chưa Up
    def force_route(node, network, gw):
        for _ in range(5):
            res = node.cmd(f'ip route add {network} via {gw}')
            if 'unreachable' not in res.lower() and 'error' not in res.lower():
                break
            time.sleep(1)

    force_route(net['CE3'], '192.168.1.0/24', '172.16.0.1')
    force_route(net['CE3'], '192.168.10.0/24', '172.16.0.2')
    force_route(net['CE3'], '192.168.20.0/24', '172.16.0.2')
    force_route(net['CE3'], '192.168.30.0/24', '172.16.0.2')

    frr_config(net['CE3'], 
               "router ospf\\n ospf router-id 10.3.0.1\\n" +
               " redistribute kernel metric 10\\n" +
               " redistribute connected\\n" +
               " network 10.3.0.0/30 area 0\\n" +
               " network 10.3.0.4/30 area 0\\nexit\\n")
    
    # 2. Spine 1
    frr_config(net['spine1'], 
               "router ospf\\n ospf router-id 10.3.0.2\\n" +
               " network 10.3.0.0/30 area 0\\n" +
               " network 10.3.1.0/30 area 0\\n" +
               " network 10.3.1.4/30 area 0\\n" +
               " network 10.3.1.8/30 area 0\\n" +
               " network 10.3.1.12/30 area 0\\nexit\\n")
               
    # 3. Spine 2
    frr_config(net['spine2'], 
               "router ospf\\n ospf router-id 10.3.0.6\\n" +
               " network 10.3.0.4/30 area 0\\n" +
               " network 10.3.2.0/30 area 0\\n" +
               " network 10.3.2.4/30 area 0\\n" +
               " network 10.3.2.8/30 area 0\\n" +
               " network 10.3.2.12/30 area 0\\nexit\\n")
               
    # 4. Leaf 1 (LAN 100)
    frr_config(net['leaf1'], 
               "router ospf\\n ospf router-id 10.3.1.2\\n" +
               " network 10.3.1.0/30 area 0\\n" +
               " network 10.3.2.0/30 area 0\\n" +
               " network 192.168.100.0/24 area 0\\nexit\\n")
               
    # 5. Leaf 2 (LAN 200 - DNS)
    frr_config(net['leaf2'], 
               "router ospf\\n ospf router-id 10.3.1.6\\n" +
               " network 10.3.1.4/30 area 0\\n" +
               " network 10.3.2.4/30 area 0\\n" +
               " network 192.168.200.0/24 area 0\\nexit\\n")
               
    # 6. Leaf 3 (LAN 210 - DB)
    frr_config(net['leaf3'], 
               "router ospf\\n ospf router-id 10.3.1.10\\n" +
               " network 10.3.1.8/30 area 0\\n" +
               " network 10.3.2.8/30 area 0\\n" +
               " network 192.168.210.0/24 area 0\\nexit\\n")

    # 7. Leaf 4 (Trống/Dự phòng)
    frr_config(net['leaf4'], 
               "router ospf\\n ospf router-id 10.3.1.14\\n" +
               " network 10.3.1.12/30 area 0\\n" +
               " network 10.3.2.12/30 area 0\\nexit\\n")
               
    info('*** ⌛ Chờ OSPF nội bộ CN3 hội tụ nhanh (15s)...\n')
    time.sleep(15)
    info('*** ✅ CN3 hoàn tất.\n')
