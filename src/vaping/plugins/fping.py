import logging
from shutil import which

import confu.schema

import vaping
from vaping.io import subprocess
from vaping.plugins import TimedProbeSchema


class FPingSchema(TimedProbeSchema):
    """
    Define a schema for FPing and also define defaults.
    """

    count = confu.schema.Int(default=5, help="Number of pings to send")
    interval = confu.schema.Str(default="1m", help="Time between pings")
    output = confu.schema.List(
        item=confu.schema.Str(), help="Determine what plugin displays output"
    )
    period = confu.schema.Int(
        default=20,
        help="Time in milliseconds that fping waits between successive packets to an individual target",
    )
    command = confu.schema.Str(default="fping", help="Command to run")


class FPingBase(vaping.plugins.TimedProbe):
    """
    FPing base plugin

    config:

    # Config

    - command (`str=fping`): command to run
    - interval (`str=1m`): time between pings
    - count (`int=5`): number of pings to send
    - period (`int=20`): time in milliseconds that fping waits
    between successive packets to an individual target

    # Instanced Attributes

    - count (`int`): number of fpings to send
    - period (`int`): time in milliseconds that fping waits between successive packets
    """

    ConfigSchema = FPingSchema

    def __init__(self, config, ctx):
        super().__init__(config, ctx)

        if not which(self.config["command"]):
            self.log.critical(
                "missing fping, install it or set `command` in the fping config"
            )
            raise RuntimeError("fping command not found - install the fping package")

        self.count = self.config.get("count")
        self.period = self.config.get("period")

    def hosts_args(self):
        """
        hosts list can contain strings specifying a host directly
        or dicts containing a "host" key to specify the host

        this way we can allow passing further config details (color, name etc.)
        with each host as well as simply dropping in addresses for quick
        setup depending on the user's needs
        """

        host_args = []
        for row in self.hosts:
            if isinstance(row, dict):
                host_args.append(row["host"])
            else:
                host_args.append(row)

        # using a set changes the order
        dedupe = list()
        for each in host_args:
            if each not in dedupe:
                dedupe.append(each)
        return dedupe

    def detect_fping_version(self):
        """Detect fping version to determine output format parser"""
        try:
            args = [self.config["command"], "-v"]
            with self.popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
                version_out = proc.stdout.read().decode("utf-8")
                if "fping: Version 5" in version_out:
                    return 5
                return 4
        except Exception as e:
            logging.error(f"Failed to detect fping version: {e}")
            return 4  # Default to v4 parser

    def parse_fping_v4(self, line):
        """Parse fping v4 output format"""
        try:
            logging.debug(line)
            (host, pings) = line.split(" : ")
            cnt = 0
            lost = 0
            times = []
            pings = pings.strip().split(" ")
            cnt = len(pings)
            for latency in pings:
                if latency == "-":
                    continue
                times.append(float(latency))

            lost = cnt - len(times)
            if lost:
                loss = lost / float(cnt)
            else:
                loss = 0.0

            rv = {
                "host": host.strip(),
                "cnt": cnt,
                "loss": loss,
                "data": times,
            }
            if times:
                rv["min"] = min(times)
                rv["max"] = max(times)
                rv["avg"] = sum(times) / len(times)
                rv["last"] = times[-1]
            return rv

        except Exception as e:
            logging.error(f"failed to get data: {e}")

    def parse_fping_v5(self, line):
        """Parse fping v5 output format"""
        try:
            # Skip lines that don't contain summary data
            if ": xmt/rcv/%loss" not in line:
                return None

            host, stats = line.split(" : ")
            host = host.strip()

            # Parse the statistics
            if "min/avg/max" in stats:
                # Format: xmt/rcv/%loss = 2/2/0%, min/avg/max = 12.3/12.5/12.8
                loss_stats, time_stats = stats.split(", ")
                xmt = int(loss_stats.split("/")[0].split("=")[1].strip())
                rcv = int(loss_stats.split("/")[1])
                loss = float(loss_stats.split("/")[2].strip(" %"))
                
                times = time_stats.split("=")[1].strip().split("/")
                min_time = float(times[0])
                avg_time = float(times[1])
                max_time = float(times[2])
                
                return {
                    "host": host,
                    "cnt": xmt,
                    "loss": loss / 100.0,
                    "data": [avg_time],  # Only average available in summary
                    "min": min_time,
                    "max": max_time,
                    "avg": avg_time,
                    "last": avg_time  # Use avg as last since actual last not available
                }
            else:
                # Format: xmt/rcv/%loss = 2/0/100%
                xmt = int(stats.split("/")[0].split("=")[1].strip())
                rcv = int(stats.split("/")[1])
                loss = float(stats.split("/")[2].strip(" %"))
                
                return {
                    "host": host,
                    "cnt": xmt,
                    "loss": loss / 100.0,
                    "data": []
                }

        except Exception as e:
            logging.error(f"failed to get data: {e}")
            return None

    def parse_verbose(self, line):
        """
        Parse fping output, detecting and using appropriate version parser

        Returns parsed fping result (dict) with:
        - host: host name
        - cnt: fpings sent
        - loss: packet loss ratio
        - data: list of individual fping times
        - min: smallest fping time (if available)
        - max: biggest fping time (if available) 
        - avg: average fping time (if available)
        - last: last fping time (if available)
        """
        if not hasattr(self, '_fping_version'):
            self._fping_version = self.detect_fping_version()

        if self._fping_version == 5:
            return self.parse_fping_v5(line)
        return self.parse_fping_v4(line)

    def _run_proc(self):
        args = [
            self.config["command"],
            "-u",
            "-C%d" % self.count,
            "-p%d" % self.period,
            "-e",
        ]
        if not hasattr(self, '_fping_version'):
            self._fping_version = self.detect_fping_version()
        
        # For fping v5 we need to add summary flag
        if self._fping_version == 5:
            args.append("-q")  # Quiet mode to only show summary
        args.extend(self.hosts_args())
        data = list()

        # get both stdout and stderr
        with self.popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as proc:
            for line in iter(proc.stdout.readline, b""):
                data.append(self.parse_verbose(line.decode("utf-8")))

        return data


@vaping.plugin.register("fping")
class FPing(FPingBase):
    """
    Run fping on configured hosts

    # Config

    - command (`str=fping`): command to run
    - interval (`str=1m`): time between pings
    - count (`int=5`): number of pings to send
    - period (`int=20`): time in milliseconds that fping waits
    between successive packets to an individual target
    """

    def init(self):
        self.hosts = []

        for name, group_config in list(self.groups.items()):
            self.hosts.extend(group_config.get("hosts", []))

    def probe(self):
        msg = self.new_message()
        msg["data"] = self._run_proc()
        return msg
