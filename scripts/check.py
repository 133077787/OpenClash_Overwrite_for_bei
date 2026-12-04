#!/usr/bin/env python3
"""校验 dist/ 里生成的覆写模块，盯的是"OpenClash 会静默跳过、内核会直接报错"的那几类问题。

检查项：
  1. 首行必须是段头（[General]），且 [YAML] 段存在
  2. [General] 的键必须落在 overwrite_file() 的 allowed_keys_types 白名单内（否则 skip General key not allowed）
  3. int / int_bool 类型的值必须是合法字面量
  4. [YAML] 段能被 YAML 解析，且四个顶层键齐全
  5. 策略组名唯一；组内引用只能指向已定义的组或内置出站
  6. 规则里的目标策略必须存在；RULE-SET 名字必须在 rule-providers 里
  7. filter / exclude-filter 不许用前瞻断言（Go RE2 不支持），且要能编译
  8. 规则字段数合法，最后一条必须是 MATCH

用法: python3 scripts/check.py [dist 目录]
退出码: 0 通过，1 有 ERROR
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # 允许在没装 PyYAML 的机器上跑降级检查
    yaml = None

# 来源: 官方指南 17-overwrite-module-examples.md §17.5.2 / 16-overwrite-module-format.md §16.2.1
ALLOWED_KEYS = {
    # string
    "EN_MODE", "PROXY_MODE", "STACK_TYPE", "FIND_PROCESS_MODE", "GEODATA_LOADER",
    "GLOBAL_UA", "INTERFACE_NAME", "LAN_INTERFACE_NAME", "CORE_TYPE", "OIX_TOKEN",
    "URLTEST_ADDRESS_MOD", "GITHUB_ADDRESS_MOD", "SMART_POLICY_PRIORITY",
    "SMART_COLLECT_RATE", "FAKEIP_RANGE", "FAKEIP_RANGE6", "CUSTOM_FAKEIP_FILTER_MODE",
    "CHINA_IP_ROUTE_DOMAIN_SOURCE", "DASHBOARD_PASSWORD",
    # list
    "COMMON_PORTS", "CHINA_IP_ROUTE_PASS", "CHINA_IP6_ROUTE_PASS",
    "INTRANET_ALLOWED_WAN_NAME", "LAN_AC_BLACK_IPS", "LAN_AC_BLACK_MACS",
    "LAN_AC_WHITE_IPS", "LAN_AC_WHITE_MACS", "WAN_AC_BLACK_IPS", "WAN_AC_BLACK_PORTS",
    # int
    "DNS_PORT", "PROXY_PORT", "TPROXY_PORT", "HTTP_PORT", "SOCKS_PORT", "MIXED_PORT",
    "CN_PORT", "TOLERANCE", "URLTEST_INTERVAL_MOD", "DELAY_START", "CHINA_IP_ROUTE",
    "CHINA_IP6_ROUTE", "IPV6_MODE", "SMART_TOLERANCE", "SMART_COLLECT_SIZE",
    "LGBM_UPDATE_INTERVAL", "GEO_UPDATE_WEEK_TIME", "GEOIP_UPDATE_WEEK_TIME",
    "GEOSITE_UPDATE_WEEK_TIME", "GEOASN_UPDATE_WEEK_TIME",
    # int_bool
    "ENABLE_REDIRECT_DNS", "ENABLE_CUSTOM_DNS", "ENABLE_RESPECT_RULES", "ENABLE_UDP_PROXY",
    "ENABLE_V6_UDP_PROXY", "DISABLE_UDP_QUIC", "DISABLE_QUIC_GO_GSO",
    "ENABLE_TCP_CONCURRENT", "ENABLE_UNIFIED_DELAY", "ENABLE_GEOIP_DAT",
    "ROUTER_SELF_PROXY", "INTRANET_ALLOWED", "SMALL_FLASH_MEMORY",
    "BYPASS_GATEWAY_COMPATIBLE", "SKIP_PROXY_ADDRESS", "STORE_FAKEIP", "IPV6_ENABLE",
    "IPV6_DNS", "APPEND_WAN_DNS", "APPEND_DEFAULT_DNS", "CUSTOM_FALLBACK_FILTER",
    "CUSTOM_FAKEIP_FILTER", "CUSTOM_HOST", "CUSTOM_NAME_POLICY",
    "ENABLE_CUSTOM_CLASH_RULES", "ENABLE_RULE_PROXY", "LAN_AC_MODE",
    # sniffer
    "ENABLE_META_SNIFFER", "ENABLE_META_SNIFFER_PURE_IP", "ENABLE_META_SNIFFER_CUSTOM",
    # geo 订阅
    "GEO_AUTO_UPDATE", "GEOIP_AUTO_UPDATE", "GEOSITE_AUTO_UPDATE", "GEOASN_AUTO_UPDATE",
    "GEO_CUSTOM_URL", "GEOIP_CUSTOM_URL", "GEOSITE_CUSTOM_URL", "GEOASN_CUSTOM_URL",
    "GEO_UPDATE_DAY_TIME", "GEOIP_UPDATE_DAY_TIME", "GEOSITE_UPDATE_DAY_TIME",
    "GEOASN_UPDATE_DAY_TIME",
    # 大陆路由
    "CHNR_AUTO_UPDATE", "CHNR_CUSTOM_URL", "CHNR6_CUSTOM_URL",
    "CHNR_UPDATE_DAY_TIME", "CHNR_UPDATE_WEEK_TIME",
    # Smart
    "AUTO_SMART_SWITCH", "SMART_ENABLE_LGBM", "SMART_PREFER_ASN", "SMART_COLLECT",
    "LGBM_AUTO_UPDATE", "LGBM_CUSTOM_URL",
    # 特殊指令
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
RULE_NEEDS_NO_TARGET = {"MATCH"}
FILTER_FIELDS = ("filter", "exclude-filter")

errors: list[str] = []
warnings: list[str] = []


def err(name: str, msg: str) -> None:
    errors.append(f"{name}: {msg}")


def warn(name: str, msg: str) -> None:
    warnings.append(f"{name}: {msg}")


def split_sections(text: str) -> tuple[list[str], dict[str, list[str]]]:
    """按段头切分。返回 (段头前的行, {段名: 行列表})。"""
    head: list[str] = []
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = re.match(r"^\[([A-Za-z]+)\]\s*$", line.strip())
        if m and not line.startswith((" ", "\t")):
            current = m.group(1)
            sections.setdefault(current, [])
            continue
        if current is None:
            head.append(line)
        else:
            sections[current].append(line)
    return head, sections


def check_file(path: Path) -> None:
    name = path.name
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()

    if not lines or lines[0].strip() != "[General]":
        err(name, f"首行必须是 [General]，实际是 {lines[0][:40]!r}")

    head, sections = split_sections(text)
    if head and any(l.strip() for l in head):
        err(name, "第一个段头之前存在非空内容，会被 overwrite_file() 忽略")

    if "YAML" not in sections:
        err(name, "缺少 [YAML] 段——本模块全靠它注入规则和策略组")
        return

    # ---- [General] ----
    general: dict[str, str] = {}
    for raw in sections.get("General", []):
        s = raw.strip()
        if not s or s.startswith(("#", ";")):
            continue
        if "=" not in s:
            err(name, f"[General] 行无法解析: {s[:60]!r}")
            continue
        k, v = s.split("=", 1)
        k, v = k.strip(), v.strip()
        general[k] = v
        if k not in ALLOWED_KEYS:
            err(name, f"[General] 键不在白名单内，会被静默跳过: {k}")
        if k in INT_KEYS and not re.fullmatch(r"-?\d+", v):
            err(name, f"{k} 应为整数，实际 {v!r}")
        if k in BOOL_INT_KEYS and v not in {"0", "1"}:
            err(name, f"{k} 应为 0/1，实际 {v!r}")

    for meta in ("NAME", "DESC", "CONFIG"):
        if not re.search(rf"^#!{meta}\s*=\s*\S", text, re.M):
            warn(name, f"缺少 #!{meta} 元信息，添加模块时表单不会自动回填")

    # ---- [YAML] ----
    yaml_text = "\n".join(sections["YAML"])
    if yaml is None:
        warn(name, "未安装 PyYAML，跳过结构解析（pip install pyyaml 后可全量校验）")
        return
    try:
        doc = yaml.safe_load(yaml_text)
    except Exception as exc:  # noqa: BLE001
        err(name, f"[YAML] 段解析失败: {exc}")
        return

    if not isinstance(doc, dict):
        err(name, "[YAML] 段解析结果不是映射")
        return

    for key in ("dns", "rule-providers!", "proxy-groups!", "rules!"):
        if key not in doc:
            err(name, f"[YAML] 缺少顶层键 {key}")

    providers = doc.get("rule-providers!") or {}
    groups = doc.get("proxy-groups!") or []
    rules = doc.get("rules!") or []

    # ---- rule-providers ----
    for pname, prov in providers.items():
        if prov.get("type") != "http":
            continue
        if "url" not in prov:
            err(name, f"rule-provider {pname} 缺少 url")
        if "behavior" not in prov:
            err(name, f"rule-provider {pname} 缺少 behavior")
        if prov.get("format") == "mrs" and prov.get("behavior") not in {
            "domain", "ipcidr", "classical",
        }:
            err(name, f"rule-provider {pname} behavior 非法: {prov.get('behavior')}")

    # ---- proxy-groups ----
    group_names: list[str] = []
    for g in groups:
        if "name" not in g or "type" not in g:
            err(name, f"策略组缺少 name/type: {g}")
            continue
        gname = g["name"]
        if gname in group_names:
            err(name, f"策略组重名: {gname}")
        group_names.append(gname)

        for field in FILTER_FIELDS:
            pat = g.get(field)
            if not pat:
                continue
            if "(?=" in pat or "(?!" in pat or "(?<=" in pat or "(?<!" in pat:
                err(name, f"{gname}.{field} 用了前瞻/后顾断言，Go RE2 不支持")
            try:
                re.compile(pat)
            except re.error as exc:
                err(name, f"{gname}.{field} 正则无法编译: {exc}")

    known = set(group_names) | BUILTIN_TARGETS
    for g in groups:
        for ref in g.get("proxies") or []:
            if ref not in known:
                err(name, f"策略组 {g.get('name')} 引用了不存在的节点/组: {ref}")
    for g in groups:
        if g.get("type") == "url-test" and not g.get("include-all"):
            warn(name, f"{g['name']} 是 url-test 但没写 include-all，可能测不到订阅节点")

    # ---- rules ----
    if not rules:
        err(name, "rules! 为空")
    else:
        last = str(rules[-1]).split(",")
        if last[0].strip().upper() != "MATCH":
            err(name, "最后一条规则必须是 MATCH，否则剩余流量会被内核默认策略接管")

    referenced: set[str] = set()
    for g in groups:
        referenced.update(g.get("proxies") or [])
    for idx, rule in enumerate(rules):
        parts = [p.strip() for p in str(rule).split(",")]
        if parts[0].upper() in RULE_NEEDS_NO_TARGET:
            if len(parts) < 2:
                err(name, f"第 {idx + 1} 条规则字段不足: {rule}")
            else:
                referenced.add(parts[1])
            continue
        if len(parts) < 3:
            err(name, f"第 {idx + 1} 条规则字段不足: {rule}")
            continue
        rtype, rval, target = parts[0].upper(), parts[1], parts[2]
        if not target:
            err(name, f"第 {idx + 1} 条规则没有目标策略: {rule}")
            continue
        referenced.add(target)
        if target not in known:
            err(name, f"第 {idx + 1} 条规则指向未知策略: {rule}")
        if rtype == "RULE-SET" and rval not in providers:
            err(name, f"第 {idx + 1} 条 RULE-SET 引用了未定义的规则集: {rval}")
        if rtype.startswith("GEOSITE") or rtype == "GEOIP":
            warn(name, f"第 {idx + 1} 条用到了 {rtype}，会依赖 Geo 数据库: {rule}")

    for gname in group_names:
        if gname not in referenced and gname not in {"🚀 节点选择"}:
            warn(name, f"策略组没有被任何规则引用（可以删或补规则）: {gname}")


def main() -> int:
    dist = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist")
    files = sorted(dist.glob("*.conf"))
    if not files:
        print(f"no .conf in {dist}", file=sys.stderr)
        return 1

    for f in files:
        check_file(f)

    for w in warnings:
        print(f"WARN  {w}")
    for e in errors:
        print(f"ERROR {e}")

    print(f"\n{len(files)} file(s): {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
