"""Néo, ton assistant personnel."""
import socket

# Réseau : on essaie l'IPv4 en premier. Quand l'IPv6 de la box ne passe pas, Python attendait
# de longues minutes avant de se rabattre sur l'IPv4 : Néo n'entendait plus rien (Google bloqué).
_getaddrinfo_origine = socket.getaddrinfo


def _getaddrinfo_ipv4_dabord(*args, **kwargs):
    adresses = _getaddrinfo_origine(*args, **kwargs)
    return sorted(adresses, key=lambda a: a[0] != socket.AF_INET)   # IPv4 devant, IPv6 en secours


socket.getaddrinfo = _getaddrinfo_ipv4_dabord
