import ipaddress
from typing import Optional, List

def is_ip_in_any_subnet_or_default(
    ip: Optional[str],
    subnets: Optional[List[ipaddress.IPv4Network | ipaddress.IPv6Network]],
    default: bool = True
) -> bool:

    if ip is None:
        return False

    try:
        ip = ipaddress.ip_address(ip)
    except ValueError:
        return False
    
    if subnets is None:
        return default

    return any([ip in subnet for subnet in subnets if ip.version == subnet.version])