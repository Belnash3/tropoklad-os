"""Малыш Тропо на рабочем столе: разговор, память, руки и мышь. Работает от имени человека, права root только через root.py."""
import grp
import os
import pwd

AUTHOR = "малыш"                               # так подписаны его изменения в журнале
STRANGER = "Ставить программы и менять систему может только хозяин компьютера."


def owner(uid: int) -> bool:
    """Хозяин компьютера: состоит в wheel, ему и sudo открыт. Гость и ребёнок с обычной записью сюда не входят."""
    try:
        who = pwd.getpwuid(uid)
        return grp.getgrnam("wheel").gr_gid in os.getgrouplist(who.pw_name, who.pw_gid)
    except KeyError:
        return False
