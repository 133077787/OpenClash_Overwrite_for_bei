# 规则维护手册

改规则只动 `src/rules/*.yaml`。这些文件里写的是**裸行**（`- ` 开头，不带缩进），
缩进由 `build.sh` 加——直接在片段里写缩进会导致产物出现 4 空格缩进，YAML 解析会歪。

## 片段职责

| 文件 | 管什么 | 改动敏感度 |
|---|---|---|
| `10-bootstrap.yaml` | 私有地址、内网、RFC1918、`lan` / `local` | 高：动错会导致局域网互访、投屏、NAS 断 |
| `15-cloudflare.yaml` | `challenges.cloudflare.com`（人机验证） | 中：动错会让带验证的站点全部过不去 |
| `20-adblock.yaml` | 广告与追踪拦截 | 中：动错会误杀正常站点 |
| `30-direct.yaml` | 直连纠正、PT/PCDN、Steam 与游戏下载 CDN、国服 | 高：顺序错了会让下载走代理 |
| `40-ai.yaml` | ChatGPT / Claude / Gemini / 长尾 AI | 低 |
| `50-media.yaml` | 流媒体、音乐、二次元、Bilibili | 低 |
| `60-social.yaml` | Telegram / X / Meta / Discord / 通讯长尾 | 低 |
| `65-nsfw.yaml` | NSFW（`category-porn`） | 低 |
| `68-google-fcm.yaml` | 谷歌 FCM 推送（mtalk 5228-5230） | 中：动错会影响 Android 推送 |
| `70-platform.yaml` | GitHub、微软、苹果、谷歌、支付、购物、游戏平台 | 低 |
| `80-final.yaml` | 自定义代理纠正、gfw、大陆兜底、`MATCH` | 高：`MATCH` 必须在最后 |

## 五种常见改动

### 1. 让某个域名走代理

优先判断它是不是"没人收录的长尾"。是的话加在 `80-final.yaml` 的 `gfw` 之前：

```yaml
- DOMAIN-SUFFIX,example.com,🚀 节点选择
```

如果它属于某个已有服务（比如是 Netflix 的新域名），加在对应片段更合适——否则会在
第 10 层才命中，中间那些层白跑一遍匹配。

### 2. 让某个域名直连

加在 `30-direct.yaml` 的 `custom_direct_domain` 之后：

```yaml
- DOMAIN-SUFFIX,example.cn,🎯 全球直连
```

位置很关键：`30-direct.yaml` 在服务规则之前，所以能"抢"回来。
如果加在 `80-final.yaml`，就抢不过前面的服务规则了。

### 3. 新增一个服务组

三处要改，少一处就会漏：

1. `src/30-groups.yaml` 加组定义（`select`，`proxies` 引用地区组，不直接写节点名）
2. `src/20-providers.yaml` 加规则集（如果要用现成分类）
3. `src/rules/` 里合适的位置加 `RULE-SET` / `DOMAIN-SUFFIX` 规则

组的 `proxies` 只引用地区组，不写具体节点名——这样换机场不用改模块。

### 4. 新增一个地区组

除了加组定义，还要：

- 把新组加进 `🚀 节点选择` 的 `proxies`
- 在 `🌏 其他地区` 的 `exclude-filter` 里补上该地区关键词，否则同一个节点会同时出现在两个组

漏了第二步不会报错，只是那个节点被两个 url-test 组重复测速、重复出现。

### 5. 临时验证某条规则是否命中

不改模块就能验证的办法：

1. 把目标规则指向的策略临时切到 `DIRECT` 或 `🚀`，看行为是否变化
2. 在 Dashboard 的 Connections 里看连接的 `Rule` / `RulePayload` 字段，直接显示命中了哪条
3. 内核日志开到 `info`，看 `match` 输出

确认后再改片段，避免"改了没生效 → 反复改"的循环。

## 顺序坑

规则是自上而下、命中即停。几个必须记住的相对顺序：

| 必须在前 | 必须在后 | 原因 |
|---|---|---|
| `private` / 内网 | 一切 | 否则局域网流量被拉进内核，投屏/NAS/互访全废 |
| 广告拦截 | 服务规则 | 否则广告域名先被某个服务列表捞走，拦不住 |
| `custom_direct` | 服务规则 | 白名单要能"抢"回被服务列表误判的域名 |
| PCDN / Steam CDN / 游戏下载 | `steam` / `category-games` | 否则下载流量会被游戏平台规则抢走，走代理 |
| `custom_proxy` / `gfw` | `cn` 域名 / `cn` IP | 已被墙的域名不能被大陆兜底吃掉 |
| `cn` 域名 | `cn` IP | 域名判定更准，IP 只是兜底 |
| `category_media` | 游戏 / 二次元 / `cn` 兜底 | 上游 include 了 `category-games-!cn`、`bahamut`、`abema`，提前会把这些从专用组抢走 |
| `68-google-fcm` | `70-platform` 里的 `RULE-SET,google` | FCM 的域名都在 google 分类里，晚一步就被「🔍 谷歌服务」吃掉 |
| `MATCH` | — | 必须是最后一条 |

## no-resolve 什么时候加

`IP-CIDR` / `GEOIP` / ipcidr 类型的 `RULE-SET` 在匹配纯 IP 连接时需要解析域名。
加 `no-resolve` 表示"不为了这条规则去解析域名"：

- 规则里的目标是 IP 段（`cn_ip`、`private_ip`、`steam_cdn_ip`）→ 加
- 规则里的目标本身是域名（`DOMAIN-SUFFIX`）→ 不适用
- 想让"域名解析出来的 IP 也参与这条规则匹配" → 不加，但会多一次 DNS 查询

本仓库里所有 ipcidr 规则都带 `no-resolve`，避免 DNS 放大。

## 校验改动

```bash
bash scripts/build.sh
python3 scripts/check.py
```

`check.py` 会报：

- 规则指向不存在的策略组（改名字忘了同步）
- `RULE-SET` 引用了没定义的规则集
- 组名重复
- 最后一条不是 `MATCH`
- 正则无法编译或用了前瞻

这些错误在 OpenClash 里大多是**静默**的：策略名写错，内核会把那条规则当成无效跳过，
表现为"规则莫名其妙不生效"，日志里也不一定有明显提示。所以本地先跑校验。

## 提交前检查

- [ ] `dist/` 三个产物都已重新生成（CI 会做，但本地先看一眼 diff）
- [ ] 新增的规则集 URL 能访问（`curl -I`）
- [ ] 新增的策略组在 `🚀 节点选择` 或对应服务组的 `proxies` 里出现
- [ ] 改过 `[General]` 的话，`check.py` 没报"键不在白名单"
