"""Read and change the summary tree that MrBayes writes (`*.con.tre`).

Handles MrBayes's FigTree format (`conformat=figtree`: a translate table and
`[&prob=...]` comments) and its simple format (support as internal node labels).
Support values are posterior probabilities (0 to 1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass(eq=False)
class Node:
    name: str = ""
    length: float | None = None
    support: float | None = None  # posterior probability of the clade below this node
    children: list["Node"] = field(default_factory=list)
    parent: "Node | None" = None
    collapsed: bool = False
    colour: str | None = None  # "#rrggbb", applies to this clade

    @property
    def is_leaf(self) -> bool:
        return not self.children

    def leaves(self) -> list["Node"]:
        if self.is_leaf:
            return [self]
        return [l for c in self.children for l in c.leaves()]

    def walk(self):
        yield self
        for c in self.children:
            yield from c.walk()

    def add(self, child: "Node") -> None:
        child.parent = self
        self.children.append(child)


class TreeError(ValueError):
    pass


# ---------------------------------------------------------------- reading

def read_nexus_tree(text: str) -> Node:
    """The first tree in a NEXUS trees block, with the translate table applied."""
    m = re.search(r"begin\s+trees\s*;(.*?)end\s*;", text, re.I | re.S)
    if not m:
        return parse_newick(text)
    body = m.group(1)
    names: dict[str, str] = {}
    tm = re.search(r"translate(.*?);", body, re.I | re.S)
    if tm:
        for line in tm.group(1).split(","):
            parts = line.split()
            if len(parts) >= 2:
                names[parts[0]] = " ".join(parts[1:]).strip("'")
    tr = re.search(r"\btree\s+[^=]+=\s*(?:\[&[UR]\]\s*)?(.*?;)", body, re.I | re.S)
    if not tr:
        raise TreeError("No tree found in the file.")
    root = parse_newick(tr.group(1))
    for n in root.walk():
        if n.is_leaf and n.name in names:
            n.name = names[n.name]
    return root


def parse_newick(text: str) -> Node:
    s = text.strip()
    if not s.endswith(";"):
        s += ";"
    i = 0

    def comment() -> str:
        nonlocal i
        if i < len(s) and s[i] == "[":
            j = s.index("]", i)
            c = s[i + 1:j]
            i = j + 1
            return c
        return ""

    def name() -> str:
        nonlocal i
        if i < len(s) and s[i] == "'":
            j = i + 1
            out = ""
            while j < len(s):
                if s[j] == "'" and j + 1 < len(s) and s[j + 1] == "'":
                    out += "'"
                    j += 2
                elif s[j] == "'":
                    break
                else:
                    out += s[j]
                    j += 1
            i = j + 1
            return out
        m = re.compile(r"[^(),:;\[\s]*").match(s, i)
        i = m.end()
        return m.group(0)

    def node() -> Node:
        nonlocal i
        n = Node()
        if s[i] == "(":
            i += 1
            while True:
                n.add(node())
                if s[i] == ",":
                    i += 1
                    continue
                if s[i] == ")":
                    i += 1
                    break
                raise TreeError(f"Unexpected '{s[i]}' in the tree.")
        label = name()
        info = comment()
        if n.children:  # an internal label is a support value in MrBayes's simple format
            try:
                n.support = float(label) if label else None
            except ValueError:
                n.name = label
        else:
            n.name = label
        pm = re.search(r"(?<![\w(])prob=([0-9.eE+-]+)", info)
        if pm:
            n.support = float(pm.group(1))
        if i < len(s) and s[i] == ":":
            i += 1
            m = re.compile(r"[0-9.eE+-]+").match(s, i)
            n.length = float(m.group(0))
            i = m.end()
            comment()
        return n

    try:
        root = node()
    except (IndexError, AttributeError, ValueError) as e:
        raise TreeError(f"The tree could not be read ({e}).") from None
    return root


# ---------------------------------------------------------------- writing and changing

def to_newick(root: Node) -> str:
    def q(n: str) -> str:
        return n if re.fullmatch(r"[A-Za-z0-9_.\-]+", n or "") else "'" + (n or "").replace("'", "''") + "'"

    def w(n: Node) -> str:
        out = "(" + ",".join(w(c) for c in n.children) + ")" if n.children else q(n.name)
        if n.children and n.support is not None and n.parent is not None:
            out += f"{n.support:.3g}"
        if n.length is not None and n.parent is not None:
            out += f":{n.length:.6g}"
        return out
    return w(root) + ";"


def reroot(root: Node, target: Node) -> Node:
    """Put the root on the branch above `target` (halfway along it). Returns the new root."""
    if target is root or target.parent is None:
        return root
    path = [target]
    while path[-1].parent is not None:
        path.append(path[-1].parent)
    lengths = [n.length or 0.0 for n in path]
    supports = [n.support for n in path]
    for c, p in zip(path, path[1:]):
        p.children.remove(c)
    new = Node()
    half = lengths[0] / 2
    new.add(target)
    target.length = half
    prev = new
    for i in range(1, len(path)):
        n = path[i]
        prev.add(n)
        # The branch between path[i-1] and path[i] keeps its length and support; only its direction flips.
        n.length = half if i == 1 else lengths[i - 1]
        n.support = supports[0] if i == 1 else supports[i - 1]
        prev = n
    old = path[-1]
    if len(old.children) == 1:  # splice out the old root
        only = old.children[0]
        parent = old.parent
        parent.children[parent.children.index(old)] = only
        only.parent = parent
        only.length = (only.length or 0.0) + (old.length or 0.0)
    new.parent = None
    new.length = None
    return new


def ladderize(root: Node) -> None:
    for n in root.walk():
        n.children.sort(key=lambda c: len(c.leaves()))


def depth(n: Node) -> float:
    d = 0.0
    while n.parent is not None:
        d += n.length or 0.0
        n = n.parent
    return d
