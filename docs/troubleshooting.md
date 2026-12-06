# 排错

只写本模块特有的问题。通用故障按 OpenClash 官方排查顺序走，本文最后给入口。

## 0. 先分清是哪一类问题

| 症状 | 先看 | 再用 |
|---|---|---|
| 内核起不来 / 插件启动失败 | 调试日志 | 本文 §3 |
| 能上网但分流不对 | Dashboard 的 Connections | 本文 §4 |
| 某个站点打不开 / 变慢 | 该连接命中的规则 | 本文 §5 |
| 改完模块没反应 | 模块开关 + 是否 restart | 本文 §2 |

---

## 1. 生成调试日志

**LuCI**：服务 → OpenClash → 运行日志 → 调试日志 → 生成日志，然后下载。

**SSH**：

```sh
/usr/share/openclash/openclash_debug.sh
# 输出: /tmp/openclash_debug.log
```

这份日志一次性包含依赖检查、最终运行配置、防火墙规则、`br_netfilter` / TPROXY 状态、
系统信息等 31 个章节，比逐条猜快得多。**任何"启动失败"类问题都先要这个。**

---

## 2. 确认模块真的生效

```sh
# 模块登记信息：enable 是否 1、config 是否 all、type/url 对不对
uci show openclash | grep -i overwrite

# 模块文件是否真的下载到本地
ls -l /etc/openclash/overwrite/

# 运行配置里是不是我们的规则（应该能看到第一条 private 和最后一条 MATCH）
grep -n '^rules:' -A3 /etc/openclash/config/*.yaml
```

三个高频失误：

1. **`config` 写成了文件名而不是路径。** 只接受 `all` 或 `/etc/openclash/config/xxx.yaml`，
   只写 `xxx.yaml` 永远不匹配，模块静默失效。
2. **只 SAVE 没重启。** 编辑器保存只落盘，必须 `/etc/init.d/openclash restart`。
   `reload` 只重载防火墙，不会重跑覆写脚本。
3. **改了 `src` 却没重新 build。** OpenClash 拉的是 `dist/` 里的产物，不是 `src/`。

确认命令：

```sh
# 模块内容里的标记行
grep -c "OpenClash_Overwrite_for_bei" /etc/openclash/overwrite/<模块名>
```

---

## 3. 启动失败

按可能性排序。

### 3.1 Smart 变体但没装 Smart 内核

现象：内核启动即退出，日志里有 `unsupported proxy group type: smart` 之类。

原因：`type: smart` 是 `vernesong/mihomo` 分支特性，上游 mihomo 没有。

处理：换用 `OpenClash_Overwrite_for_bei.conf`（Url-test 变体），
或先在「插件设置 → 版本更新」切到 Smart 内核再启用本变体。

### 3.2 规则集拉不下来

现象：内核报 provider 相关的解析/加载错误，或规则数为 0。

```sh
# 看模块是否下载成功
ls -l /etc/openclash/overwrite/

# 看内核能不能出网解析
nslookup raw.githubusercontent.com 127.0.0.1
```

处理：确认路由器 DNS 正常、GitHub 可达；必要时把 `20-providers.yaml` 里的
`raw.githubusercontent.com` 换成镜像域名，或改用 `GITHUB_ADDRESS_MOD` 让插件替换 provider URL。

### 3.3 `format: mrs` 不被支持

现象：provider 加载报格式错误。

处理：把该 provider 的 `format: mrs` 改成 `yaml`，URL 从 meta-rules-dat 的 `meta` 分支换成
`master` 分支的 `.yaml`。两个分支目录结构一致，文件名相同。

### 3.4 广告 provider 行为不匹配

`adblock_reject.mrs` 按 `behavior: domain` 使用。若日志提示该规则集内容与 behavior 不符，
改 `src/20-providers.yaml` 里 `adblock` 那一条的三个字段即可：

- `behavior: classical`
- `format: yaml`
- `url` 换成 `.../main/adblock_reject.yaml`（作者 README 给的写法）

只在原条目上改，不要另起一个 `rule-providers` 键——重复的顶层键会整体覆盖掉前面所有 provider。

### 3.6 规则集全部空转

现象：所有流量都走 `MATCH → 漏网之鱼`，日志里 `match Match` 密集出现，但内核能起来。

```sh
SEC=$(uci get openclash.config.dashboard_password)
curl -s -H "Authorization: Bearer $SEC" http://127.0.0.1:9090/providers/rules \
  | tr ',' '\n' | grep '"ruleCount":0'
ls /etc/openclash/rule_provider/ | wc -l
```

`ruleCount:0` 的就是空转的。常见原因是首次拉取失败（GitHub 或镜像不通）且本地无缓存。
先修通网络再重启；或按 README 改 `PROVIDER_PREFIX` 重新构建产物。

> 规则集落盘后有本地缓存（`path: ./rule_provider/<名称>`），网络断了不影响已缓存的，
> 所以这个故障基本只发生在首次安装、清过缓存、或新增 provider 之后。

### 3.5 `[General]` 的键被静默跳过

现象：某一项设置怎么都不生效。

原因：`[General]` 只接受 `allowed_keys_types` 白名单里的键，其他键会被 `check_type()` 拦下，
日志里记 `skip General key not allowed`。

```sh
grep -n "skip General key" /tmp/openclash.log
```

处理：`scripts/check.py` 会在本地就拦住这类问题——它就是按同一份白名单校验的。

---

## 4. 分流不对

用 Dashboard 的 **Connections** 看具体连接的 `Rule` / `RulePayload`，这是唯一可靠的判断依据，
不要靠"感觉"。

### 4.1 该代理的走了直连

按顺序排查：

1. 是不是被第 1 层 `private` / RFC1918 命中？目标 IP 是不是内网段
2. 是不是被第 3 层 `custom_direct_domain` 命中？（Aethersailor 的列表里可能有它）
3. 是不是被第 11 层 `cn_domain` / `cn_ip` 吃掉了？国内 CDN 的域名经常出现在国外服务的页面里
4. 是不是压根没被任何规则命中，落到了 `MATCH` → 漏网之鱼 → 而漏网之鱼指向了直连

验证办法：把「🎯 全球直连」组临时切到 `🚀 节点选择`。如果站点突然能通，说明是第 11 层吃的；
如果还是直连，说明命中的是第 1/3 层或 `MATCH`。

### 4.2 该直连的走了代理

对称排查：命中规则是不是落在第 6–9 层的某个服务组，而那个组的默认出口是代理。

常见：`google-cn` 没命中导致 Google 静态资源走代理（表现为页面能开但很慢）；
`category-games` 抢在 `category_game_download` 之前（顺序被改动过）。

### 4.3 全部流量都走代理 / 全部直连

- 全代理：`PROXY_MODE` 是不是被切成 `global` 了；或「🐟 漏网之鱼」被切到 `🚀`
- 全直连：`PROXY_MODE = direct`；或「🎯 全球直连」被切到 `DIRECT` 且规则大量指向它

`PROXY_MODE` 在运行状态页可以一键切换，误触很常见。

---

## 5. 站点异常

### 5.1 打不开 / 连接被重置

先判断是不是被广告表误杀：把「🛑 广告拦截」组切到 `DIRECT`。恢复正常即确认误杀。

确认后：

- 短期：保持该组为 `DIRECT`（会影响所有广告拦截）
- 长期：在 `src/rules/20-adblock.yaml` **之前**加一条显式放行（放 `10-bootstrap.yaml` 末尾），
  因为 `RULE-SET` 命中即停，只有更靠前的规则能抢回来

### 5.2 慢，但能开

- 命中了一个地理上很远的地区组（比如国内站点命中了 `🗽 美国节点`）
- `CHINA_IP_ROUTE` 被关掉了，大陆流量也进了内核
- Fake-IP 下 `fake-ip-filter` 缺项，导致本该直连的域名走了代理解析

### 5.3 游戏 NAT 变 Strict / 派对连不上

`fake-ip-filter` 里要有对应平台的 STUN / 联机域名（本仓库已含 PSN、Xbox、Nintendo、战网）。
另外确认 `EN_MODE` 不是 `fake-ip-tun`——TUN 会改变 NAT 行为，对 NAT 类型敏感的场景
应该用 `fake-ip-mix` 或保持纯 REDIRECT/TPROXY。

### 5.4 智能家居 App 找不到设备

`mijia.cloud` / `mi.com` / `xiaomi.com` 必须在 `fake-ip-filter` 里，否则设备拿不到真 IP。
本仓库已含；如果自己加过 `+.qq.com` 之类的大范围规则，注意别把 UDP 广播需要的域名也吞了。

### 5.5 IPv6 变体的两个典型故障

| 现象 | 原因 | 处理 |
|---|---|---|
| 国内 v6 通、国外 v6 不通 | 客户端拿到了 ULA 但网关指向主路由 | 客户端默认网关改成旁路由的 v6 地址 |
| v6 全通但不走代理 | 客户端网关指向了主路由，v6 完全绕过旁路由 | 同上；或干脆关掉客户端 v6 |

旁路由侧还要关掉自身的 RA / DHCPv6，避免和主路由抢客户端配置（多 RA 源会导致 v6 时通时断）。

---

## 6. 通用排查入口

本模块之外的问题，按官方顺序走：

1. 调试日志（本文 §1）
2. 日志不足时按 `14-diagnostics.md` §14.2 的决策树给精确 CLI 命令
3. 错误关键字对照 `03-errors.md` §3.1–3.16
4. 仍未解决：插件侧查 [OpenClash Issues](https://github.com/vernesong/OpenClash/issues)，
   内核侧查 [Mihomo Issues](https://github.com/MetaCubeX/mihomo/issues)
5. 字段语义查 [Mihomo Wiki](https://wiki.metacubex.one/config/)

提 issue 时附上：调试日志相关片段、`uci show openclash` 的 overwrite 部分、
以及 Dashboard 里那条连接的 `Rule` / `RulePayload`。
