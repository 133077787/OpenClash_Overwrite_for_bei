#!/usr/bin/env bash
# 把 src/ 片段渲染成两种交付形态：
#
#   覆写形态（dist/*.conf）
#     一个自包含模块，[YAML] 段 + rules! / proxy-groups! / rule-providers! 全量替换，
#     config=all，多订阅通用。
#
#   完整配置形态（dist/yaml/*.yaml + dist/*_full.conf）
#     渲染一份完整 YAML，薄壳 .conf 用 DOWNLOAD_FILE 拉下来 + CONFIG_FILE 切过去，
#     订阅链接由 [Overwrite] 的 ruby_map_edit 注入 $EN_KEY。
#     适合需要自控 proxy-providers / 健康检查 / 节点过滤的场景。
#
#   bash scripts/build.sh              # 全部形态（含广告拦截）
#   ADBLOCK=0 bash scripts/build.sh    # 不含广告拦截
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/src"
DIST="$ROOT/dist"
ADBLOCK="${ADBLOCK:-1}"
# 规则集 / 完整配置的下载前缀。默认直连 raw.githubusercontent.com（实测 200/0.5s）。
# 需要镜像时显式传入：PROVIDER_PREFIX=https://v4.gh-proxy.org/ bash scripts/build.sh
# 注意 gh-proxy 落在 Cloudflare 段，某些机场节点连 CF 整段 RST，反而更不稳。
PROVIDER_PREFIX="${PROVIDER_PREFIX-}"

rm -rf "$DIST"
mkdir -p "$DIST" "$DIST/yaml"

# 给所有 raw.githubusercontent.com 的地址套上镜像前缀（前缀为空则原样输出）
mirror() {
  if [ -n "${PROVIDER_PREFIX}" ]; then
    sed "s|https://raw.githubusercontent.com/|${PROVIDER_PREFIX}https://raw.githubusercontent.com/|g"
  else
    cat
  fi
}

# 输出一个片段：ADBLOCK=1 时只去掉标记行，ADBLOCK=0 时连同块内容一起删掉
emit() {
  if [ "$ADBLOCK" = "1" ]; then
    sed -e '/^# >>> ADBLOCK$/d' -e '/^# <<< ADBLOCK$/d' "$1"
  else
    awk '/^# >>> ADBLOCK$/ { skip = 1; next } /^# <<< ADBLOCK$/ { skip = 0; next } !skip' "$1"
  fi
}

# 把 00-general.conf 里和变体相关的行按 env 文件替换掉
render_general() {
  local name="$1"
  sed \
    -e "s|^#!NAME = .*|#!NAME = ${name}|" \
    -e "s|^#!DESC = .*|#!DESC = ${VARIANT_DESC}|" \
    -e "s|^CORE_TYPE = .*|CORE_TYPE = ${CORE_TYPE}|" \
    -e "s|^AUTO_SMART_SWITCH = .*|AUTO_SMART_SWITCH = ${AUTO_SMART_SWITCH}|" \
    -e "s|^SMART_ENABLE_LGBM = .*|SMART_ENABLE_LGBM = ${SMART_ENABLE_LGBM}|" \
    -e "s|^SMART_TOLERANCE = .*|SMART_TOLERANCE = ${SMART_TOLERANCE}|" \
    -e "s|^SMART_POLICY_PRIORITY = .*|SMART_POLICY_PRIORITY = ${SMART_POLICY_PRIORITY}|" \
    -e "s|^IPV6_ENABLE = .*|IPV6_ENABLE = ${IPV6_ENABLE}|" \
    -e "s|^IPV6_DNS = .*|IPV6_DNS = ${IPV6_DNS}|" \
    -e "s|^IPV6_MODE = .*|IPV6_MODE = ${IPV6_MODE}|" \
    -e "s|^CHINA_IP6_ROUTE = .*|CHINA_IP6_ROUTE = ${CHINA_IP6_ROUTE}|" \
    -e "s|^ENABLE_V6_UDP_PROXY = .*|ENABLE_V6_UDP_PROXY = ${ENABLE_V6_UDP_PROXY}|" \
    -e "s|^FAKEIP_RANGE6 = .*|FAKEIP_RANGE6 = ${FAKEIP_RANGE6}|" \
    "$SRC/00-general.conf"
}

# 输出策略组片段。smart 变体在构建期就把 url-test 渲染成 type: smart：
# 插件的 AUTO_SMART_SWITCH 转换发生在 [YAML] 之前，会被 proxy-groups! 整个覆盖掉，
# 所以只能在这里直出，否则就是"Smart 内核跑普通 url-test"。
emit_groups() {
  if [ "${GROUPS_SMART:-0}" = "1" ]; then
    emit "$SRC/30-groups.yaml" | awk -v tol="${SMART_TOLERANCE}" -v prio="${SMART_POLICY_PRIORITY}" '
      /^    type: url-test$/ {
        print "    type: smart"
        print "    tolerance: " tol
        print "    policy-priority: \"" prio "\""
        next
      }
      { print }
    '
  else
    emit "$SRC/30-groups.yaml"
  fi
}

# 规则片段按文件名顺序拼成一个列表，统一缩进 2 空格
emit_rules() {
  for f in "$SRC"/rules/*.yaml; do
    case "$f" in
      */20-adblock.yaml) [ "$ADBLOCK" = "1" ] || continue ;;
    esac
    sed 's/^/  /; s/^  $//' "$f"
  done
}

build_override() {
  local env_file="$1" name out
  # shellcheck disable=SC1090
  . "$env_file"
  name="${VARIANT_NAME}${VARIANT_SUFFIX}"
  out="$DIST/${name}.conf"

  {
    render_general "$name"
    printf '\n[YAML]\n'
    emit "$SRC/10-dns.yaml"
    emit "$SRC/20-providers.yaml" | mirror
    emit_groups
    printf '\nrules!:\n'
    emit_rules
  } >"$out"

  printf 'override %-48s %s lines\n' "${out#"$ROOT/"}" "$(wc -l <"$out" | tr -d ' ')"
}

build_full() {
  local env_file="$1" name yaml_out conf_out cfg_path
  # shellcheck disable=SC1090
  . "$env_file"
  name="${VARIANT_NAME}${VARIANT_SUFFIX}"
  yaml_out="$DIST/yaml/${CONFIG_BASENAME}"
  conf_out="$DIST/${name}.conf"
  cfg_path="/etc/openclash/config/${CONFIG_BASENAME}"

  # ---- 完整 YAML ----
  {
    printf '# 完整配置形态，由 scripts/build.sh 从 src/ 渲染生成，不要手改。\n'
    printf '# 端口 / 运行模式 / TUN / Sniffer 仍由 OpenClash 的 yml_change.sh 写入，这里不重复。\n'
    emit "$SRC/10-dns.yaml"
    printf '\n'
    emit "$SRC/full/proxy-providers.yaml"
    printf '\n'
    emit "$SRC/20-providers.yaml" | sed 's/^rule-providers!:/rule-providers:/' | mirror
    printf '\n'
    emit "$SRC/30-groups.yaml" | sed 's/^proxy-groups!:/proxy-groups:/'
    printf '\nrules:\n'
    emit_rules
  } >"$yaml_out"

  # ---- 薄壳模块 ----
  {
    render_general "$name"
    printf '\n#!ENV = EN_KEY\n'
    printf '\n# ── 完整配置形态：切到自建配置；每次启动重新拉取，无计划任务 ──\n'
    printf '# CONFIG_FILE 只接受 /etc/openclash/ 下的普通文件；先切路径，再由 DOWNLOAD_FILE 落盘；cron=0 不注册计划任务，force=true 每次启动重拉\n'
    printf 'CONFIG_FILE = %s\n' "$cfg_path"
    dl_url=$(printf '%s/dist/yaml/%s' "$RAW_BASE" "$CONFIG_BASENAME" | mirror)
    printf 'DOWNLOAD_FILE = url=%s, path=%s, cron=0, force=true\n' "$dl_url" "$cfg_path"
    printf '\n[Overwrite]\n'
    printf '# 把机场订阅链接写进完整配置的 proxy-providers.sub.url（EN_KEY 来自模块的 param / #!ENV）\n'
    printf '%s\n' 'ruby_map_edit "$CONFIG_FILE" "['"'"'proxy-providers'"'"']" "sub" "['"'"'url'"'"']" "$EN_KEY"'
  } >"$conf_out"

  printf 'full     %-48s %s lines\n' "${yaml_out#"$ROOT/"}" "$(wc -l <"$yaml_out" | tr -d ' ')"
  printf 'shell    %-48s %s lines\n' "${conf_out#"$ROOT/"}" "$(wc -l <"$conf_out" | tr -d ' ')"
}

for env_file in "$ROOT"/profiles/url-test.env "$ROOT"/profiles/smart.env "$ROOT"/profiles/ipv6.env; do
  build_override "$env_file"
done

build_full "$ROOT/profiles/full.env"

printf '\ndone. ADBLOCK=%s\n' "$ADBLOCK"
