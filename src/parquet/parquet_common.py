#!/usr/bin/env python3
# Shared helpers for the Layer 1 / Layer 2 JSON -> Parquet conversion
# (established 2026-12-10, following the Layer 1.5 routine).
"""Generic lossless flattening of JSON documents into typed cells.

A document is flattened to (field_path, value_type, value) cells:
- dict keys join with '.', list indices append '[i]'.
- value_type is one of int / float / str / bool / null / empty_dict /
  empty_list. The int-vs-float-vs-bool distinction of the source JSON is
  preserved per cell, and an explicit null is a cell of its own, so a
  present-but-null key stays distinguishable from an absent key.
Reconstruction (unflatten) plus strict deep comparison (types must match
exactly) is the stage-2 proof that the conversion is lossless.
"""
import hashlib
import json
import re


def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical_sha256(obj):
    return sha256_bytes(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode("utf-8"))


def type_tag(v):
    if v is None:
        return "null"
    if type(v) is bool:
        return "bool"
    if type(v) is int:
        return "int"
    if type(v) is float:
        return "float"
    if type(v) is str:
        return "str"
    raise TypeError(f"unsupported scalar type: {type(v)}")


def flatten(obj, prefix, out):
    """Append (field_path, value_type, value) cells for obj to out."""
    if isinstance(obj, dict):
        if not obj:
            out.append((prefix, "empty_dict", None))
            return
        for k, v in obj.items():
            # Escape path separators inside keys (2026-12-23 OCR-pool
            # bodies carry substitution keys like ".->監" / "入.税->入湯税");
            # keys without separators keep their previous field_path.
            ek = k.replace("\\", "\\\\").replace(".", "\\.").replace("[", "\\[")
            flatten(v, f"{prefix}.{ek}" if prefix else ek, out)
    elif isinstance(obj, list):
        if not obj:
            out.append((prefix, "empty_list", None))
            return
        for i, v in enumerate(obj):
            flatten(v, f"{prefix}[{i}]", out)
    else:
        out.append((prefix, type_tag(obj), obj))


_SEG = re.compile(r"^((?:\\.|\[|[^\[])*?)((?:\[\d+\])*)$")


def parse_path(path):
    """'a.b[2].c' -> [('k','a'), ('k','b'), ('i',2), ('k','c')]"""
    tokens = []
    for seg in re.split(r"(?<!\\)(?:\\\\)*\.", path):
        m = _SEG.match(seg)
        key, idxs = m.group(1), m.group(2)
        key = key.replace("\\.", ".").replace("\\[", "[").replace("\\\\", "\\")
        if key:
            tokens.append(("k", key))
        for n in re.findall(r"\[(\d+)\]", idxs):
            tokens.append(("i", int(n)))
    return tokens


def unflatten(cells):
    """Rebuild a document from (field_path, value_type, value) cells."""
    root = None
    for path, tag, value in cells:
        if tag == "null":
            value = None
        elif tag == "empty_dict":
            value = {}
        elif tag == "empty_list":
            value = []
        tokens = parse_path(path)
        if root is None:
            root = [] if tokens[0][0] == "i" else {}
        node = root
        for j, (kind, tok) in enumerate(tokens):
            last = j == len(tokens) - 1
            nxt = None if last else ([] if tokens[j + 1][0] == "i" else {})
            if kind == "k":
                if last:
                    node[tok] = value
                else:
                    if tok not in node:
                        node[tok] = nxt
                    node = node[tok]
            else:
                while len(node) <= tok:
                    node.append(None)
                if last:
                    node[tok] = value
                else:
                    if node[tok] is None:
                        node[tok] = nxt
                    node = node[tok]
    return root


def deep_compare(a, b, path="$", mismatches=None, counter=None):
    """Strict comparison: types must be identical (int != float != bool),
    dict key sets must match exactly, lists elementwise. Counts every
    leaf (scalar or empty container) compared in counter[0]."""
    if mismatches is None:
        mismatches = []
    if counter is None:
        counter = [0]
    if type(a) is not type(b):
        if len(mismatches) < 20:
            mismatches.append({"path": path, "kind": "type",
                               "json": f"{type(a).__name__}:{a!r}"[:120],
                               "parquet": f"{type(b).__name__}:{b!r}"[:120]})
        return mismatches
    if isinstance(a, dict):
        if not a:
            counter[0] += 1
            return mismatches
        if set(a.keys()) != set(b.keys()):
            if len(mismatches) < 20:
                mismatches.append({"path": path, "kind": "keys",
                                   "json_only": sorted(set(a) - set(b))[:10],
                                   "parquet_only": sorted(set(b) - set(a))[:10]})
            return mismatches
        for k in a:
            deep_compare(a[k], b[k], f"{path}.{k}", mismatches, counter)
    elif isinstance(a, list):
        if not a:
            counter[0] += 1
            return mismatches
        if len(a) != len(b):
            if len(mismatches) < 20:
                mismatches.append({"path": path, "kind": "length",
                                   "json": len(a), "parquet": len(b)})
            return mismatches
        for i, (x, y) in enumerate(zip(a, b)):
            deep_compare(x, y, f"{path}[{i}]", mismatches, counter)
    else:
        counter[0] += 1
        if a != b:
            if len(mismatches) < 20:
                mismatches.append({"path": path, "kind": "value",
                                   "json": repr(a)[:120],
                                   "parquet": repr(b)[:120]})
    return mismatches
