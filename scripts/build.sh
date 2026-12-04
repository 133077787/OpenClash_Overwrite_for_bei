#!/usr/bin/env bash
# 把 src/ 片段拼装成可被 OpenClash 直接订阅的覆写模块。
#
#   bash scripts/build.sh              # 生成全部变体（含广告拦截）
#   ADBLOCK=0 bash scripts/build.sh    # 生成不含广告拦截的版本
#
# 产物在 dist/，文件名 = VARIANT_NAME + VARIANT_SUFFIX + .conf
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$ROOT/src"
DIST="$ROOT/dist"
ADBLOCK="${ADBLOCK:-1}"

rm -rf "$DIST"
mkdir -p "$DIST"

# 输出一个片段：ADBLOCK=1 时只去掉标记行，ADBLOCK=0 时连同块内容一起删掉
emit() {
  if [ "$ADBLOCK" = "1" ]; then
    sed -e '/^# >>> ADBLOCK$/d' -e '/^# <<< ADBLOCK$/d' "$1"
  else
    awk '/^# >>> ADBLOCK$/ { skip = 1; next } /^# <<< ADBLOCK$/ { skip = 0; next } !skip' "$1"
  fi
}

assemble() {
  local env_file="$1"
  local name out

  # shellcheck disable=SC1090
  . "$env_file"

  name="${VARIANT_NAME}${VARIANT_SUFFIX}"
  out="$DIST/${name}.conf"

  {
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

    printf '\n[YAML]\n'

    emit "$SRC/10-dns.yaml"
    emit "$SRC/20-providers.yaml"
    emit "$SRC/30-groups.yaml"

    printf '\nrules!:\n'
    for f in "$SRC"/rules/*.yaml; do
      case "$f" in
        */20-adblock.yaml) [ "$ADBLOCK" = "1" ] || continue ;;
      esac
      sed 's/^/  /; s/^  $//' "$f"
    done
  } >"$out"

  printf 'built %-52s %s lines\n' "${out#"$ROOT/"}" "$(wc -l <"$out" | tr -d ' ')"
}

for env_file in "$ROOT"/profiles/url-test.env "$ROOT"/profiles/smart.env "$ROOT"/profiles/ipv6.env; do
  assemble "$env_file"
done

printf '\ndone. ADBLOCK=%s\n' "$ADBLOCK"
