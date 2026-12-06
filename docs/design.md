# 设计说明

记的是"为什么这样写"，不是"怎么写"。改配置前先看这里，能省掉一轮回滚。

## 1. 交付形态：两种，共用一套源

OpenClash 的覆写有两级：

- `[General]`：改 UCI（`openclash.@overwrite[0]`），在 `yml_change.sh` / `yml_rules_change.sh` **之前**生效，影响插件行为
- `[Overwrite]` / `[YAML]`：在 `yml_change.sh` 与 `yml_rules_change.sh` **之后**执行，可直接覆盖脚本的全部输出（包括插件硬编码的 `allow-lan`、`sniffer` 等）

原型选择「`DOWNLOAD_FILE` 拉整份 YAML + `CONFIG_FILE` 切过去」，等于把整个配置文件的所有权拿走。
好处是完全可控，坏处是多一个外部依赖：下载失败、cron 没跑、GitHub 抽风，任何一种都会让插件带着旧配置启动。

本仓库只用 `[YAML]` 的四个键：

```yaml
[YAML]
dns:              # 合并，覆盖 nameserver / fake-ip-filter
rule-providers!   # 强制替换整个数组
proxy-groups!     # 强制替换整个数组
rules!            # 强制替换整个数组
```

`!` 后缀是"强制替换整个值，不递归"。这意味着订阅里原有的 `rule-providers` / `proxy-groups` / `rules`
被整体丢弃，不会出现"两套规则拼在一起、互相抢匹配"的情况。

**代价**：订阅方自带的特殊策略组会消失。对自用场景这是可接受的——节点仍然通过 `include-all` 全部进来，
丢掉的只是分组外壳。

### 1.1 为什么又补了一份"完整配置形态"

覆写形态有个能力边界：它只能改"插件生成的配置里有什么"，改不了 `proxy-providers` 怎么定义。
节点过滤、健康检查地址与间隔、`udp` / `skip-cert-verify` 这类 per-provider 参数，都握在订阅/插件手里。

完整配置形态把这份权力拿回来：`src/full/proxy-providers.yaml` 直接定义 provider，
薄壳 `.conf` 只做三件事——`DOWNLOAD_FILE` 落盘、`CONFIG_FILE` 切路径、`ruby_map_edit` 注入订阅 URL。

代价是**多一个失败点**：下载失败就没有配置可用，而覆写形态最坏情况只是规则退回订阅自带。
所以两种形态并存，默认用覆写形态，需要动 provider 参数时再切。

两者渲染自同一批片段（`dns` / `rule-providers` / `proxy-groups` / `rules`），
差别只在构建脚本把 `rules!` 写成 `rules:`、外加一段 `proxy-providers`。

## 2. 为什么不拆成多个模块

`[YAML]` 是逐段合并的：同一个顶层键在整份文件里只能出现一次，重复出现时后写的覆盖先写的（YAML 映射语义）。
所以「规则拆成多个文件、各自写 `rules!:`」这条路走不通——最后只剩最后一个文件的规则。

解决办法是把"片段"下沉到构建期：`src/rules/*.yaml` 里写裸的 `- RULE,...` 行，
`build.sh` 按文件名顺序拼进一个 `rules!:` 并统一缩进。这样：

- 维护时一个主题一个文件，改动面小
- 产出只有一个 `rules!`，语义明确
- 顺序由文件名前缀（`10-` / `20-` …）固定，不依赖编辑器排序

同理，`dns` / `rule-providers!` / `proxy-groups!` 各自独占一个源文件，从根上避免重复键。

## 3. 正则：只用 RE2 能吃的语法

内核的 `filter` 走 Go 的 `regexp`（RE2），不支持前瞻 `(?=...)`、后顾 `(?<=...)`。
原型里的 `^(?=.*(?i)(港|🇭🇰|HK)).*$` 依赖内核是否换了正则引擎，属于不可控因素。

本仓库的写法：

```yaml
filter: '(?i)(香港|港|\bhk\b|hong ?kong)'
exclude-filter: '(?i)(台湾|臺灣|\btw\b|taiwan|剩余|到期|官网)'
```

- 只用 `(?i)` 整体忽略大小写 + `|` 分组
- "排除某地区"用 `exclude-filter` 表达，不做负向前瞻
- 英文缩写加 `\b` 边界，避免 `us` 命中 `plus`

`scripts/check.py` 会拦住任何 `(?=` / `(?!` / `(?<=` / `(?<!`。

## 4. 不依赖 Geo 数据库

`GEOSITE,netflix,...` 和 `GEOIP,CN,...` 都要求 `geosite.dat` / `country.mmdb` 就位。
新装路由器第一次启动时 Geo 数据往往还没下完，此时内核会直接报错退出——这类问题在 issue 里很常见。

本仓库把每个分类都换成 `rule-providers` 指向 mrs：

```yaml
- RULE-SET,netflix,🎞 国外媒体
- RULE-SET,cn_ip,🎯 全球直连,no-resolve
```

`mrs` 是自包含的二进制规则集，不依赖任何外部数据库。代价是首次启动要拉 40 多个文件（十几 MB），
之后按 `interval` 更新。对家用宽度和 flash 都不是问题，但确实需要 `interval` 别设太小。

## 5. DNS：Fake-IP 单栈，只放国内 DoH，不配 fallback

`ENABLE_CUSTOM_DNS=0` 让 `yml_dns_custom()` 不写 `nameserver` / `fallback` / `default-nameserver`，
`CUSTOM_FAKEIP_FILTER=0` 让它也不写 `fake-ip-filter`。DNS 段完全由 `[YAML]` 提供，
避免"插件写一遍、模块再覆盖一遍"的顺序不确定问题。

按官方指南 `09-settings-dns-ac-ipv6.md` §11.3.1 的建议：Fake-IP 下 `nameserver` 只负责直连类域名，
非直连域名交给远端节点解析。因此：

- `nameserver` 只放 `doh.pub` / `alidns`，国内解析最快
- **不配 `fallback`**：配了反而会把非直连域名在本地解析一遍，既慢又可能泄露
- `proxy-server-nameserver` 同源，用于解析机场节点域名
- `default-nameserver` 必须是 IP，用来引导 DoH 主机名解析

`fake-ip-filter` 保留局域网、NTP、STUN、游戏 NAT、智能家居、DDNS 探测这些"必须拿真 IP"的域名。
漏了会表现为：NTP 不同步、游戏 NAT 类型变 Strict、智能家居 App 找不到设备、DDNS 写到代理出口 IP。

## 5.1 镜像：默认直连，不要默认 gh-proxy

`GITHUB_ADDRESS_MOD` 在本项目**不起作用**：它替换的是插件生成配置里的 provider URL，
而 `[YAML]` 的 `rule-providers!` 在两个脚本之后整体覆盖，替换结果被丢掉。

所以规则集地址只能是构建期决定的：`build.sh` 的 `PROVIDER_PREFIX`（**默认空 = 直连**）
可给所有 `raw.githubusercontent.com` 套前缀，覆盖 49 个 rule-provider 与完整形态的
`DOWNLOAD_FILE`。

### 为什么默认不用 gh-proxy

曾经把默认值设成 `https://v4.gh-proxy.org/`，结果插件起不来。实测原因：

| 目标 | 解析 | 结果 |
|---|---|---|
| `v4.gh-proxy.org` | Cloudflare `104.16.150.177` | `000`，5s 超时 |
| `raw.githubusercontent.com` | Fastly `185.199.x` | `200`，0.5s |

该机场的节点连 Cloudflare 整段被 RST（`challenges.cloudflare.com`、`cp.cloudflare.com`
同样 `000`）。更糟的是 `DOWNLOAD_FILE` 不快速失败，而是挂满 **4 分半**，然后 OpenClash
判定模块无效、回退到订阅自带的 `2he1.yaml`（无 `dns` 段）——表现为"点了启动但内核没起来"。

所以：**默认直连**。要镜像就显式传 `PROVIDER_PREFIX`，并且挑一个不落在 Cloudflare 上的镜像。

## 6. 策略组：为什么是 37 个

分层逻辑：

1. **入口层**（节点选择 / 自动选择 / 手动选择）
2. **地区层**（5 个 url-test + 其他地区）：给上层组当"可复用的出口选项"，避免每个服务组重复写节点名
3. **服务层**（AI / 流媒体 / 社交 / 平台 / 支付 / 游戏）：一个服务一个组
4. **开关层**（广告拦截 / 全球直连 / 下载直连 / 漏网之鱼）：承担"临时改变行为"的职责

服务层不直接引用节点，只引用地区组。这样换机场时区域正则一命中，所有服务组自动跟着走；
某个服务要换区，只改它自己的组，不影响别人。

`lazy: true` 只在组被实际使用时才测速，37 个组不会变成 37 份常驻测速任务。

## 7. 旁路由相关

| 选项 | 值 | 依据 |
|---|---|---|
| `EN_MODE` | `fake-ip` | 日常首选；REDIRECT/TPROXY 的批量吞吐与直连同级，TUN 低一个数量级 |
| `CHINA_IP_ROUTE` | `1` | 绕过大陆：解析到国内 IP 的流量不进内核，显著降开销 |
| `BYPASS_GATEWAY_COMPATIBLE` | `0` | 只 SNAT 被绕过的转发流量；能正常上网就不开（§9.5.1） |
| `ROUTER_SELF_PROXY` | `1` | 路由器自身更新、DDNS、检测要走代理 |
| `SKIP_PROXY_ADDRESS` | `1` | 解析节点域名并加入 localnetwork，防代理嵌套 |
| `DISABLE_UDP_QUIC` | `1` | 对 LAN 侧 UDP 443 REJECT，逼 YouTube 回落 TCP；不影响内核自身 Hysteria/TUIC |

IPv6 变体额外开 `IPV6_ENABLE=1` / `IPV6_DNS=1` / `CHINA_IP6_ROUTE=1` / `FAKEIP_RANGE6`。
注意这几项只是配置侧，客户端网关和旁路由 RA 必须在系统侧自己处理，否则会出现
"国内 v6 不通"或"v6 绕过代理"（§9.5.1 的三种形态）。

## 8. Smart 变体为什么要构建期直出 type: smart

Smart 是 `vernesong/mihomo` 分支的特性：内核把 `type: url-test` / `load-balance` 的组
转成 `type: smart`，再由内核决定节点（ASN → 手动 → 缓存 → 延迟/抖动/丢包加权）。

**但靠 `AUTO_SMART_SWITCH` 是不够的。** 转换由 `yml_rules_change.sh` 完成，它在
`[YAML]` 之前执行；我们的 `proxy-groups!` 整体替换会把这批转好的组再换回 `url-test`，
`SMART_POLICY_PRIORITY` / `SMART_TOLERANCE` 也一起失效——结果就是"Smart 内核跑普通测速组"。

所以 smart 变体在**构建期**就把 `type: url-test` 渲染成 `type: smart`，并逐组写入
`tolerance` 与 `policy-priority`；`check.py` 里有断言：`_smart.conf` 必须含 `smart`、
不得含 `url-test`。

```ini
[General]
CORE_TYPE = Smart
AUTO_SMART_SWITCH = 1
SMART_TOLERANCE = 150
SMART_POLICY_PRIORITY = 香港节点:1.2;新加坡节点:1.1;美国节点:1.1
```

`[General]` 里仍保留 `CORE_TYPE = Smart` 与 `AUTO_SMART_SWITCH = 1`：
前者告诉插件用哪个内核，后者保证插件不做二次处理（此时已没有 url-test 组可转）。
`SMART_POLICY_PRIORITY` 的系数 >1 提权、<1 降权，支持正则匹配组名；
默认先用内核自带模型（`SMART_ENABLE_LGBM=0`），攒够数据再自己训练替换。
