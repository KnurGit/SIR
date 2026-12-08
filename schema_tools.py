"""Schemat z zajęć 1 (profil_schema.json) rozszerzony o jawne null dla brakujących wartości."""
import copy, json, os
HERE = os.path.dirname(os.path.abspath(__file__))

def _nullable(node, defs):
    if "$ref" in node:
        node = {**copy.deepcopy(defs[node["$ref"].split("/")[-1]]), **{k: v for k, v in node.items() if k != "$ref"}}
    if node.get("type") == "object":
        node["properties"] = {k: _nullable(v, defs) for k, v in node["properties"].items()}
        return node
    t = node["type"]
    node["type"] = [t, "null"] if isinstance(t, str) else t + ["null"]
    if "enum" in node and None not in node["enum"]:
        node["enum"] = node["enum"] + [None]
    return node

def load_schema(path=None, nullable=True):
    s = json.load(open(path or os.path.join(HERE, "profil_schema.json"), encoding="utf-8"))
    if not nullable: return s
    s = copy.deepcopy(s); defs = s.get("$defs", {})
    s["properties"] = {k: _nullable(v, defs) for k, v in s["properties"].items()}
    s["$id"] = s["$id"].replace(".json", "-nullable.json")
    s["title"] += " (wersja z null dla brakujących wartości)"
    return s

def leaf_paths(schema):
    """[(kategoria, podkategoria, cecha)] dla wszystkich 49 cech."""
    return [(c, l1, f) for c, cd in schema["properties"].items() for l1, ld in cd["properties"].items() for f in ld["properties"]]

def empty_profile(schema):
    return {c: {l1: {f: None for f in ld["properties"]} for l1, ld in cd["properties"].items()} for c, cd in schema["properties"].items()}

if __name__ == "__main__":
    s = load_schema(); json.dump(s, open(os.path.join(HERE, "profil_schema_nullable.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(len(leaf_paths(s)), "cech")
