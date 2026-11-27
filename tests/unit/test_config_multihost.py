from distristore.common.config import Config


def test_node_addrs_default_and_explicit():
    c = Config(host="10.0.0.5", node_base_port=9000, node_count=2)
    assert c.node_addrs == [("10.0.0.5", 9000), ("10.0.0.5", 9001)]
    assert c.bind == "10.0.0.5"
    c = Config(nodes="192.168.1.11:8001, 192.168.1.12:8001", bind_host="0.0.0.0")
    assert c.node_addrs == [("192.168.1.11", 8001), ("192.168.1.12", 8001)] and c.bind == "0.0.0.0"
