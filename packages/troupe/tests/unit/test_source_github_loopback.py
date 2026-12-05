"""The GitHub source and core agree on which endpoints are on this machine: core allows a
credential over plain http only to them, and the source reaches only them without the
environment's proxy, so a credential never goes to a proxy over plain http (spec:
source-protocol, "The credential's value is in the source's environment"; sources, "A source's
credential never crosses the network unencrypted")."""

import ipaddress

from hypothesis import example, given
from hypothesis import strategies as st

from troupe.core.runtimes import is_loopback
from troupe_source_github import api


def _url(host: str) -> str:
    return f"http://[{host}]:8080" if ":" in host else f"http://{host}:8080"


HOSTS = st.one_of(
    st.ip_addresses().map(str),
    st.ip_addresses(v=6).map(lambda a: ipaddress.IPv6Address(a).exploded),
    st.sampled_from(["localhost", "LocalHost", "localhost.example.com", "example.com", ""]),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789.-", min_size=1, max_size=20),
)


@given(HOSTS)
@example("127.0.0.2")
@example("::ffff:127.0.0.1")
@example("0:0:0:0:0:0:0:1")
def test_the_source_and_core_agree_on_loopback(host: str) -> None:
    url = _url(host)
    assert api.is_loopback(url) == is_loopback(url)
