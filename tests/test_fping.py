import os

import vaping.daemon
import vaping.plugins.fping
from vaping import plugin

expect_verbose_v4 = {
    "fe80:b:a:d::1 : 36.42 36.26 36.51 36.24 36.67 36.25 36.19 36.27": {
        "host": "fe80:b:a:d::1",
        "min": 36.19,
        "max": 36.67,
        "avg": 36.35,
        "cnt": 8,
        "loss": 0.0,
        "last": 36.27,
    },
    "10.130.133.1 : 273.89 298.10 322.58": {
        "host": "10.130.133.1",
        "min": 273.89,
        "max": 322.58,
        "avg": 298.19,
        "cnt": 3,
        "loss": 0.0,
        "last": 322.58,
    },
    "10.130.133.2 : 100 - 50": {
        "host": "10.130.133.2",
        "min": 50.0,
        "max": 100.0,
        "avg": 75.0,
        "cnt": 3,
        "loss": 0.333,
        "last": 50,
    },
    "10.130.133.2 : - - -": {
        "host": "10.130.133.2",
        "cnt": 3,
        "loss": 1,
    },
    "example.com: Temporary failure in name resolution": {},
}

expect_verbose_v5 = {
    "8.8.8.8 : xmt/rcv/%loss = 2/2/0%, min/avg/max = 12.3/12.5/12.8": {
        "host": "8.8.8.8",
        "min": 12.3,
        "max": 12.8,
        "avg": 12.5,
        "cnt": 2,
        "loss": 0.0,
        "data": [12.5],
        "last": 12.5,
    },
    "8.8.8.7 : xmt/rcv/%loss = 2/0/100%": {
        "host": "8.8.8.7",
        "cnt": 2,
        "loss": 1.0,
        "data": [],
    },
}


def test_parse_verbose_v4():
    fping = vaping.plugins.fping.FPing({"interval": "5s"}, None)
    fping._fping_version = 4
    for line, expected in list(expect_verbose_v4.items()):
        res = fping.parse_verbose(line)
        if expected:
            for k, v in list(expected.items()):
                assert res
                if isinstance(v, float):
                    assert abs(v - res[k]) < 0.002
                else:
                    assert v == res[k]
        else:
            assert not res

def test_parse_verbose_v5():
    fping = vaping.plugins.fping.FPing({"interval": "5s"}, None)
    fping._fping_version = 5
    for line, expected in list(expect_verbose_v5.items()):
        res = fping.parse_verbose(line)
        if expected:
            for k, v in list(expected.items()):
                assert res
                if isinstance(v, float):
                    assert abs(v - res[k]) < 0.002
                else:
                    assert v == res[k]
        else:
            assert not res


def test_run_probe(this_dir):
    config_dir = os.path.join(this_dir, "data", "config", "fping")
    daemon = vaping.daemon.Vaping(config_dir=config_dir)
    probes = daemon.config.get("probes", None)

    fping = plugin.get_probe(probes[0], daemon.plugin_context)
    msg = fping.probe()
    print(msg)
