import time
from mininet.log import info

def frr_config(node, commands):
    """Bơm cấu hình vtysh cho FRR."""
    tmp_file = f'/tmp/{node.name}/_apply_bb.cfg'
    real_cmds = commands.replace('\\n', '\n')
    full_cfg = f"configure terminal\n{real_cmds}\nend\nwrite memory\n"
    with open(tmp_file, 'w') as f:
        f.write(full_cfg)
    node.cmd(f'vtysh < {tmp_file} 2>/dev/null')
    time.sleep(0.2)
    
def setup_vpls_gretap(net):
    """Sử dụng GRETAP Tunnel để thiết lập VPLS: HUB & SPOKE (PE1 làm Hub)
       Giúp tránh lặp vòng Broadcast Storm mà không cần chờ 30 giây hội tụ STP!"""
    pe_info = {
        'PE1': ('1.1.1.1', 'PE1-eth2'),
        'PE2': ('2.2.2.2', 'PE2-eth2'),
        'PE3': ('3.3.3.3', 'PE3-eth2'),
    }
    
    # Tạo Bridge trên cả 3 PE
    for pe_name, (_, ce_intf) in pe_info.items():
        pe = net[pe_name]
        pe.cmd('ip link add br-vpls type bridge')
        # Tắt STP để Bridge đẩy dữ liệu ngay lập tức (Vì Hub-and-Spoke không có vòng lặp)
        pe.cmd('ip link set br-vpls type bridge stp_state 0')
        pe.cmd('ip link set br-vpls up')
        pe.cmd(f'ip link set {ce_intf} master br-vpls')

    # Xây dựng Hub-and-Spoke GRETAP Tunnels
    hub_name, hub_lo = 'PE1', pe_info['PE1'][0]
    spokes = ['PE2', 'PE3']
    
    for sp_name in spokes:
        sp_lo = pe_info[sp_name][0]
        # PE1 (Hub) -> Spoke
        tun_hub = f'gre-{sp_name.lower()}'
        net[hub_name].cmd(f'ip link add {tun_hub} type gretap local {hub_lo} remote {sp_lo}')
        net[hub_name].cmd(f'ip link set {tun_hub} up')
        net[hub_name].cmd(f'ip link set {tun_hub} master br-vpls')
        
        # Spoke -> PE1 (Hub)
        tun_sp = 'gre-pe1'
        net[sp_name].cmd(f'ip link add {tun_sp} type gretap local {sp_lo} remote {hub_lo}')
        net[sp_name].cmd(f'ip link set {tun_sp} up')
        net[sp_name].cmd(f'ip link set {tun_sp} master br-vpls')

    # Bật/tắt lại cầu nối để ép Linux Kernel làm mới trạng thái (Fix lỗi câm bridge)
    for pe_name in ['PE1', 'PE2', 'PE3']:
        net[pe_name].cmd('ip link set br-vpls down')
        net[pe_name].cmd('ip link set br-vpls up')

def run(net):
    info('*** [CONFIG] Cấu hình MPLS Backbone (OSPF Underlay & LDP)...\n')
    
    pes, ps = ['PE1','PE2','PE3'], ['P1','P2','P3','P4']
    
    # Ép kiểu Point-to-Point cho toàn bộ kết nối Vật lý ở Backbone để hội tụ OSPF/LDP tức thời
    for name in pes + ps:
        node = net[name]
        p2p_cfg = ""
        for intf in node.intfList():
            if intf.name != 'lo':
                if intf.name in ['PE1-eth2', 'PE2-eth2', 'PE3-eth2']:
                    continue
                p2p_cfg += f"interface {intf.name}\\n ip ospf network point-to-point\\nexit\\n"
        if p2p_cfg:
            frr_config(node, p2p_cfg)
            
    
    # 1. Cấu hình OSPF Backbone Area 0
    frr_config(net['PE1'], "router ospf\\n ospf router-id 1.1.1.1\\n network 1.1.1.1/32 area 0\\n network 10.0.51.0/30 area 0\\n network 10.0.53.0/30 area 0\\nexit\\n")
    frr_config(net['PE2'], "router ospf\\n ospf router-id 2.2.2.2\\n network 2.2.2.2/32 area 0\\n network 10.0.63.0/30 area 0\\n network 10.0.64.0/30 area 0\\nexit\\n")
    frr_config(net['PE3'], "router ospf\\n ospf router-id 3.3.3.3\\n network 3.3.3.3/32 area 0\\n network 10.0.72.0/30 area 0\\n network 10.0.74.0/30 area 0\\nexit\\n")
    
    frr_config(net['P1'],  "router ospf\\n ospf router-id 4.4.4.1\\n network 4.4.4.1/32 area 0\\n network 10.0.12.0/30 area 0\\n network 10.0.13.0/30 area 0\\n network 10.0.14.0/30 area 0\\n network 10.0.51.0/30 area 0\\nexit\\n")
    frr_config(net['P2'],  "router ospf\\n ospf router-id 4.4.4.2\\n network 4.4.4.2/32 area 0\\n network 10.0.12.0/30 area 0\\n network 10.0.23.0/30 area 0\\n network 10.0.24.0/30 area 0\\n network 10.0.72.0/30 area 0\\nexit\\n")
    frr_config(net['P3'],  "router ospf\\n ospf router-id 4.4.4.3\\n network 4.4.4.3/32 area 0\\n network 10.0.13.0/30 area 0\\n network 10.0.23.0/30 area 0\\n network 10.0.34.0/30 area 0\\n network 10.0.53.0/30 area 0\\n network 10.0.63.0/30 area 0\\nexit\\n")
    frr_config(net['P4'],  "router ospf\\n ospf router-id 4.4.4.4\\n network 4.4.4.4/32 area 0\\n network 10.0.14.0/30 area 0\\n network 10.0.24.0/30 area 0\\n network 10.0.34.0/30 area 0\\n network 10.0.64.0/30 area 0\\n network 10.0.74.0/30 area 0\\nexit\\n")

    info('*** ⌛ Chờ OSPF Backbone hội tụ (15s)...\n')
    time.sleep(15)

    # 2. Cấu hình LDP
    info('*** Cấu hình LDP để phân phối nhãn MPLS...\n')
    for p in ['PE1']: frr_config(net[p], "mpls ldp\\n router-id 1.1.1.1\\n address-family ipv4\\n discovery transport-address 1.1.1.1\\n interface PE1-eth0\\n exit\\n interface PE1-eth1\\n exit\\n exit-address-family\\nexit\\n")
    for p in ['PE2']: frr_config(net[p], "mpls ldp\\n router-id 2.2.2.2\\n address-family ipv4\\n discovery transport-address 2.2.2.2\\n interface PE2-eth0\\n exit\\n interface PE2-eth1\\n exit\\n exit-address-family\\nexit\\n")
    for p in ['PE3']: frr_config(net[p], "mpls ldp\\n router-id 3.3.3.3\\n address-family ipv4\\n discovery transport-address 3.3.3.3\\n interface PE3-eth0\\n exit\\n interface PE3-eth1\\n exit\\n exit-address-family\\nexit\\n")
    for p in ['P1']:  frr_config(net[p], "mpls ldp\\n router-id 4.4.4.1\\n address-family ipv4\\n discovery transport-address 4.4.4.1\\n interface P1-eth0\\n exit\\n interface P1-eth1\\n exit\\n interface P1-eth2\\n exit\\n interface P1-eth3\\n exit\\n exit-address-family\\nexit\\n")
    for p in ['P2']:  frr_config(net[p], "mpls ldp\\n router-id 4.4.4.2\\n address-family ipv4\\n discovery transport-address 4.4.4.2\\n interface P2-eth0\\n exit\\n interface P2-eth1\\n exit\\n interface P2-eth2\\n exit\\n interface P2-eth3\\n exit\\n exit-address-family\\nexit\\n")
    for p in ['P3']:  frr_config(net[p], "mpls ldp\\n router-id 4.4.4.3\\n address-family ipv4\\n discovery transport-address 4.4.4.3\\n interface P3-eth0\\n exit\\n interface P3-eth1\\n exit\\n interface P3-eth2\\n exit\\n interface P3-eth3\\n exit\\n interface P3-eth4\\n exit\\n exit-address-family\\nexit\\n")
    for p in ['P4']:  frr_config(net[p], "mpls ldp\\n router-id 4.4.4.4\\n address-family ipv4\\n discovery transport-address 4.4.4.4\\n interface P4-eth0\\n exit\\n interface P4-eth1\\n exit\\n interface P4-eth2\\n exit\\n interface P4-eth3\\n exit\\n interface P4-eth4\\n exit\\n exit-address-family\\nexit\\n")

    info('*** ⌛ Chờ LDP Backbone hội tụ (15s)...\n')
    time.sleep(15)

    # Bật MPLS Input
    for name in pes + ps:
        net[name].cmd('for i in /proc/sys/net/mpls/conf/*/input; do echo 1 > $i 2>/dev/null; done')

    # 3. VPLS L2VPN
    info('*** Cấu hình VPLS GRETAP Data Plane (Hub-and-Spoke để tắt triệt để STP)...\n')
    setup_vpls_gretap(net)
    
    info('*** ⌛ Chờ VPLS ổn định (2s)...\n')
    time.sleep(2)

    # Dời IP từ PE Physical interface sang Bridge Interface (Do enslaved) - BỎ VÌ VPLS LÀ L2
    # PE1, PE2, PE3 chỉ đóng vai trò L2 Switch đẩy frame vào GRE Tunnel qua MPLS.
    
    info('*** ✅ Backbone MPLS VPLS hoàn tất.\n')
