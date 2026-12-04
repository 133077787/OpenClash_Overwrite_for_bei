#!/usr/bin/env python3
"""校验 dist/ 下的两种交付形态，盯的是"OpenClash 会静默跳过、内核会直接报错"的那几类问题。

  dist/*.conf       覆写形态：必须有 [YAML] 段，四段结构齐全
  dist/*_full.conf  完整配置形态：没有 [YAML]，必须有 CONFIG_FILE + DOWNLOAD_FILE，
                    并校验它指向的 dist/yaml/*.yaml 本身
  dist/yaml/*.yaml  渲染出的完整配置

检查项：
  1. 首行必须是段头（[General]）
  2. [General] 的键必须落在 overwrite_file() 的 allowed_keys_types 白名单内
  3. int / int_bool 类型的值必须是合法字面量
  4. YAML 能被解析，四个顶层键齐全（dns / rule-providers / proxy-groups / rules）
  5. 策略组名唯一；组内引用只能指向已定义的组或内置出站
  6. 规则目标策略必须存在；RULE-SET 名字必须在 rule-providers 里
  7. filter / exclude-filter 不许出现前瞻断言（Go RE2 不支持），且要能编译
  8. 最后一条规则必须是 MATCH
  9. 回归守卫：不许再用 cp.cloudflare.com 当测速地址（该机场实测不通），
     url-test 组不许加 lazy（面板会显示无延迟）

用法: python3 scripts/check.py [dist 目录]
退出码: 0 通过，1 有 ERROR
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    yaml = None

# 来源: 官方指南 17-overwrite-module-examples.md §17.5.2 / 16-overwrite-module-format.md §16.2.1
ALLOWED_KEYS = {
    "EN_MODE", "PROXY_MODE", "STACK_TYPE", "FIND_PROCESS_MODE", "GEODATA_LOADER",
    "GLOBAL_UA", "INTERFACE_NAME", "LAN_INTERFACE_NAME", "CORE_TYPE", "OIX_TOKEN",
    "URLTEST_ADDRESS_MOD", "GITHUB_ADDRESS_MOD", "SMART_POLICY_PRIORITY",
    "SMART_COLLECT_RATE", "FAKEIP_RANGE", "FAKEIP_RANGE6", "CUSTOM_FAKEIP_FILTER_MODE",
    "CHINA_IP_ROUTE_DOMAIN_SOURCE", "DASHBOARD_PASSWORD",
    "COMMON_PORTS", "CHINA_IP_ROUTE_PASS", "CHINA_IP6_ROUTE_PASS",
    "INTRANET_ALLOWED_WAN_NAME", "LAN_AC_BLACK_IPS", "LAN_AC_BLACK_MACS",
    "LAN_AC_WHITE_IPS", "LAN_AC_WHITE_MACS", "WAN_AC_BLACK_IPS", "WAN_AC_BLACK_PORTS",
    "DNS_PORT", "PROXY_PORT", "TPROXY_PORT", "HTTP_PORT", "SOCKS_PORT", "MIXED_PORT",
    "CN_PORT", "TOLERANCE", "URLTEST_INTERVAL_MOD", "DELAY_START", "CHINA_IP_ROUTE",
    "CHINA_IP6_ROUTE", "IPV6_MODE", "SMART_TOLERANCE", "SMART_COLLECT_SIZE",
    "LGBM_UPDATE_INTERVAL", "GEO_UPDATE_WEEK_TIME", "GEOIP_UPDATE_WEEK_TIME",
    "GEOSITE_UPDATE_WEEK_TIME", "GEOASN_UPDATE_WEEK_TIME",
    "ENABLE_REDIRECT_DNS", "ENABLE_CUSTOM_DNS", "ENABLE_RESPECT_RULES", "ENABLE_UDP_PROXY",
    "ENABLE_V6_UDP_PROXY", "DISABLE_UDP_QUIC", "DISABLE_QUIC_GO_GSO",
    "ENABLE_TCP_CONCURRENT", "ENABLE_UNIFIED_DELAY", "ENABLE_GEOIP_DAT",
    "ROUTER_SELF_PROXY", "INTRANET_ALLOWED", "SMALL_FLASH_MEMORY",
    "BYPASS_GATEWAY_COMPATIBLE", "SKIP_PROXY_ADDRESS", "STORE_FAKEIP", "IPV6_ENABLE",
    "IPV6_DNS", "APPEND_WAN_DNS", "APPEND_DEFAULT_DNS", "CUSTOM_FALLBACK_FILTER",
    "CUSTOM_FAKEIP_FILTER", "CUSTOM_HOST", "CUSTOM_NAME_POLICY",
    "ENABLE_CUSTOM_CLASH_RULES", "ENABLE_RULE_PROXY", "LAN_AC_MODE",
    "ENABLE_META_SNIFFER", "ENABLE_META_SNIFFER_PURE_IP", "ENABLE_META_SNIFFER_CUSTOM",
    "GEO_AUTO_UPDATE", "GEOIP_AUTO_UPDATE", "GEOSITE_AUTO_UPDATE", "GEOASN_AUTO_UPDATE",
    "GEO_CUSTOM_URL", "GEOIP_CUSTOM_URL", "GEOSITE_CUSTOM_URL", "GEOASN_CUSTOM_URL",
    "GEO_UPDATE_DAY_TIME", "GEOIP_UPDATE_DAY_TIME", "GEOSITE_UPDATE_DAY_TIME",
    "GEOASN_UPDATE_DAY_TIME",
    "CHNR_AUTO_UPDATE", "CHNR_CUSTOM_URL", "CHNR6_CUSTOM_URL",
    "CHNR_UPDATE_DAY_TIME", "CHNR_UPDATE_WEEK_TIME",
    "AUTO_SMART_SWITCH", "SMART_ENABLE_LGBM", "SMART_PREFER_ASN", "SMART_COLLECT",
    "LGBM_AUTO_UPDATE", "LGBM_CUSTOM_URL",
    "SYSTEM_HOST", "AGE_SECRET_KEY", "AGE_PUBLIC_KEY", "CONFIG_FILE", "SUB_INFO_URL",
    "DOWNLOAD_FILE", "RESTART",
}
INT_KEYS = {
    "DNS_PORT", "PROXY_PORT", "TPROXY_PORT", "HTTP_PORT", "SOCKS_PORT", "MIXED_PORT",
    "CN_PORT", "TOLERANCE", "URLTEST_INTERVAL_MOD", "DELAY_START", "CHINA_IP_ROUTE",
    "CHINA_IP6_ROUTE", "IPV6_MODE", "SMART_TOLERANCE", "SMART_COLLECT_SIZE",
    "LGBM_UPDATE_INTERVAL",
}
BOOL_INT_KEYS = {
    "ENABLE_REDIRECT_DNS", "ENABLE_CUSTOM_DNS", "ENABLE_RESPECT_RULES", "ENABLE_UDP_PROXY",
    "ENABLE_V6_UDP_PROXY", "DISABLE_UDP_QUIC", "DISABLE_QUIC_GO_GSO", "ENABLE_TCP_CONCURRENT",
    "ENABLE_UNIFIED_DELAY", "ENABLE_GEOIP_DAT", "ROUTER_SELF_PROXY", "INTRANET_ALLOWED",
    "SMALL_FLASH_MEMORY", "BYPASS_GATEWAY_COMPATIBLE", "SKIP_PROXY_ADDRESS", "STORE_FAKEIP",
    "IPV6_ENABLE", "IPV6_DNS", "APPEND_WAN_DNS", "APPEND_DEFAULT_DNS",
    "CUSTOM_FALLBACK_FILTER", "CUSTOM_FAKEIP_FILTER", "CUSTOM_HOST", "CUSTOM_NAME_POLICY",
    "ENABLE_CUSTOM_CLASH_RULES", "ENABLE_RULE_PROXY", "LAN_AC_MODE",
    "ENABLE_META_SNIFFER", "ENABLE_META_SNIFFER_PURE_IP", "ENABLE_META_SNIFFER_CUSTOM",
    "AUTO_SMART_SWITCH", "SMART_ENABLE_LGBM", "SMART_PREFER_ASN", "SMART_COLLECT",
    "LGBM_AUTO_UPDATE", "CHNR_AUTO_UPDATE",
}
BUILTIN_TARGETS = {"DIRECT", "REJECT", "REJECT-DROP", "PASS", "GLOBAL", "COMPATIBLE"}
NO_TARGET_RULES = {"MATCH"}
FILTER_FIELDS = ("filter", "exclude-filter")
REQUIRED_KEYS = ("dns", "rule-providers", "proxy-groups", "rules")
BAD_TEST_HOST = "cp.cloudflare.com"   # 该机场的节点连它会 RST，不能用作测速地址
WATCHED_YAML: set[str] = set()

errors: list[str] = []
warnings: list[str] = []


def err(where: str, msg: str) -> None:
    errors.append(f"{where}: {msg}")


def warn(where: str, msg: str) -> None:
    warnings.append(f"{where}: {msg}")


def split_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """按段头切分。返回 (段头前的行, {段名: 行列表})。"""
    head: list[str] = []
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = re.match(r"^\[([A-Za-z]+)\]\s*$", line)
        if m:
            current = m.group(1)
            sections.setdefault(current, [])
            continue
        if current is None:
            head.append(line)
        else:
            sections[current].append(line)
    return head, sections


def parse_general(label: str, lines: list[str]) -> dict[str, str]:
    general: dict[str, str] = {}
    for raw in lines:
        s = raw.strip()
        if not s or s.startswith(("#", ";")):
            continue
        if "=" not in s:
            err(label, f"[General] 行无法解析: {s[:60]!r}")
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip()
        general[k] = v
        if k not in ALLOWED_KEYS:
            err(label, f"[General] 键不在白名单内，会被静默跳过: {k}")
        if k in INT_KEYS and not re.fullmatch(r"-?\d+", v):
            err(label, f"{k} 应为整数，实际 {v!r}")
        if k in BOOL_INT_KEYS and v not in {"0", "1"}:
            err(label, f"{k} 应为 0/1，实际 {v!r}")
    return general


def validate_doc(label: str, doc: dict, require_providers: bool = False) -> None:
    """对一份（覆写段或完整配置）的结构化内容做检查。"""
    if require_providers and not doc.get("proxy-providers"):
        err(label, "proxy-providers 缺失或为空 —— 完整配置形态没有节点来源")
    providers = doc.get("rule-providers") or {}
    groups = doc.get("proxy-groups") or []
    rules = doc.get("rules") or []

    for key in REQUIRED_KEYS:
        if key not in doc:
            err(label, f"缺少顶层键 {key}")

    for pname, prov in providers.items():
        if not isinstance(prov, dict):
            err(label, f"rule-provider {pname} 结构异常")
            continue
        if prov.get("type") == "http":
            if "url" not in prov:
                err(label, f"rule-provider {pname} 缺少 url")
            if "behavior" not in prov:
                err(label, f"rule-provider {pname} 缺少 behavior")
            if BAD_TEST_HOST in str(prov.get("url", "")):
                warn(label, f"rule-provider {pname} 指向 {BAD_TEST_HOST}（实测不通）")

    for pname, prov in (doc.get("proxy-providers") or {}).items():
        if not isinstance(prov, dict):
            err(label, f"proxy-provider {pname} 结构异常")
            continue
        if prov.get("type") == "http" and not str(prov.get("url", "")).strip():
            err(label, f"proxy-provider {pname} 缺少 url（完整配置形态要靠 ruby_map_edit 注入）")
        hc = prov.get("health-check") or {}
        if hc.get("enable") and BAD_TEST_HOST in str(hc.get("url", "")):
            err(label, f"proxy-provider {pname} 的健康检查用了 {BAD_TEST_HOST}，实测该地址不通")

    group_names: list[str] = []
    for g in groups:
        if not isinstance(g, dict) or "name" not in g or "type" not in g:
            err(label, f"策略组缺少 name/type: {g}")
            continue
        gname = g["name"]
        if gname in group_names:
            err(label, f"策略组重名: {gname}")
        group_names.append(gname)

        for field in FILTER_FIELDS:
            pat = g.get(field)
            if not pat:
                continue
            if any(x in pat for x in ("(?=", "(?!", "(?<=", "(?<!")):
                err(label, f"{gname}.{field} 用了前瞻/后顾断言，Go RE2 不支持")
            try:
                re.compile(pat)
            except re.error as exc:
                err(label, f"{gname}.{field} 正则无法编译: {exc}")
        if g.get("type") == "url-test" and g.get("lazy"):
            warn(label, f"{gname} 用了 lazy: true，面板会长时间显示无延迟")

    known = set(group_names) | BUILTIN_TARGETS
    for g in groups:
        if not isinstance(g, dict):
            continue
        for ref in g.get("proxies") or []:
            if ref not in known:
                err(label, f"策略组 {g.get('name')} 引用了不存在的节点/组: {ref}")
        if g.get("type") == "url-test" and not g.get("include-all"):
            warn(label, f"{g['name']} 是 url-test 但没写 include-all，可能测不到订阅节点")

    if not rules:
        err(label, "rules 为空")
    else:
        last = str(rules[-1]).split(",")
        if last[0].strip().upper() != "MATCH":
            err(label, "最后一条规则必须是 MATCH，否则剩余流量会被内核默认策略接管")

    referenced: set[str] = set()
    for g in groups:
        if isinstance(g, dict):
            referenced.update(g.get("proxies") or [])

    for idx, rule in enumerate(rules):
        parts = [p.strip() for p in str(rule).split(",")]
        if parts[0].upper() in NO_TARGET_RULES:
            if len(parts) < 2:
                err(label, f"第 {idx + 1} 条规则字段不足: {rule}")
            else:
                referenced.add(parts[1])
            continue
        if len(parts) < 3:
            err(label, f"第 {idx + 1} 条规则字段不足: {rule}")
            continue
        rtype, rval, target = parts[0].upper(), parts[1], parts[2]
        if not target:
            err(label, f"第 {idx + 1} 条规则没有目标策略: {rule}")
            continue
        referenced.add(target)
        if target not in known:
            err(label, f"第 {idx + 1} 条规则指向未知策略: {rule}")
        if rtype == "RULE-SET" and rval not in providers:
            err(label, f"第 {idx + 1} 条 RULE-SET 引用了未定义的规则集: {rval}")
        if rtype.startswith("GEOSITE") or rtype == "GEOIP":
            warn(label, f"第 {idx + 1} 条用到了 {rtype}，会依赖 Geo 数据库: {rule}")

    for gname in group_names:
        if gname not in referenced and gname != "🚀 节点选择":
            warn(label, f"策略组没有被任何规则引用（可以删或补规则）: {gname}")


def load_yaml(label: str, text: str) -> dict | None:
    if yaml is None:
        warn(label, "未安装 PyYAML，跳过结构解析（pip install pyyaml 后可全量校验）")
        return None
    try:
        doc = yaml.safe_load(text)
    except Exception as exc:  # noqa: BLE001
        err(label, f"YAML 解析失败: {exc}")
        return None
    if not isinstance(doc, dict):
        err(label, "解析结果不是映射")
        return None
    # 去掉强制替换操作符后缀（rules! / proxy-groups! / rule-providers!）
    return {(k.rstrip("!") if isinstance(k, str) else k): v for k, v in doc.items()}


def check_yaml_file(path: Path, require_providers: bool = False) -> None:
    label = f"dist/yaml/{path.name}"
    WATCHED_YAML.add(path.name)
    doc = load_yaml(label, path.read_text(encoding="utf-8"))
    if doc is not None:
        validate_doc(label, doc, require_providers)


def check_conf(path: Path, dist: Path) -> None:
    label = path.name
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if not lines or lines[0].strip() != "[General]":
        err(label, f"首行必须是 [General]，实际是 {lines[0][:40]!r}")

    head, sections = split_sections(text)
    if head and any(l.strip() for l in head):
        err(label, "第一个段头之前存在非空内容，会被 overwrite_file() 忽略")

    general = parse_general(label, sections.get("General", []))
    for meta in ("NAME", "DESC", "CONFIG"):
        if not re.search(rf"^#!{meta}\s*=\s*\S", text, re.M):
            warn(label, f"缺少 #!{meta} 元信息，添加模块时表单不会自动回填")

    if "YAML" in sections:
        doc = load_yaml(label, "\n".join(sections["YAML"]))
        if doc is not None:
            validate_doc(label, doc)
        return

    # 完整配置形态
    if "CONFIG_FILE" not in general:
        err(label, "既没有 [YAML] 段，也没有 CONFIG_FILE —— 这份模块不会生效")
    if "DOWNLOAD_FILE" not in general:
        err(label, "完整配置形态必须用 DOWNLOAD_FILE 把 YAML 落到 CONFIG_FILE 指向的路径")
    cfg = general.get("CONFIG_FILE", "")
    if cfg:
        if not cfg.startswith("/etc/openclash/"):
            err(label, f"CONFIG_FILE 必须在 /etc/openclash/ 下，实际 {cfg}")
        target = dist / "yaml" / Path(cfg).name
        if not target.exists():
            err(label, f"CONFIG_FILE 指向的 yaml 不在 dist/yaml/ 里: {target.name}")
        else:
            check_yaml_file(target, require_providers=True)
            doc = load_yaml(label, target.read_text(encoding="utf-8"))
            for slot in (doc or {}).get("proxy-providers") or {}:
                if f'"{slot}"' not in text or "$EN_KEY_" not in text:
                    err(label, f"槽位 {slot} 没有对应的 ruby_map_edit 注入，订阅链接填了也不会生效")


def main() -> int:
    dist = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist")
    confs = sorted(dist.glob("*.conf"))
    if not confs:
        print(f"no .conf in {dist}", file=sys.stderr)
        return 1

    for f in confs:
        check_conf(f, dist)

    for y in sorted((dist / "yaml").glob("*.yaml")):
        if y.name not in WATCHED_YAML:
            warn(f"dist/yaml/{y.name}", "没有任何 .conf 的 CONFIG_FILE 指向它（孤儿产物）")
            check_yaml_file(y)

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")

    print(f"\n{len(confs)} conf(s): {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
