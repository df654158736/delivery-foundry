# Delivery 交付工具使用指南

在业务仓根目录读 AGENTS.md 和最新用户决定。用 `delivery --version` 核对项目选中的工具。命令行需要 Git、Python 3.10 及以上版本和 Linux 本地文件系统。默认无需 Hook。

## 按项目选择入口

- **共享文档**　按 `.delivery/project.json` 读取项目规范和活动清单。运行 `delivery status`，对照主线、告警、代码和原始证据。共享看板是离线快照。
- **个人需求**　主工作目录的 `.delivery/project.local.json` 优先，也支持未跟踪且声明个人模式的 `.delivery/project.json`。团队配置与个人配置须属于同一框架。运行 `delivery check --brief` 做日常轻检，全面检查直接运行 `delivery check`。个人工作台连接本机服务。
- **关联工作树**　从当前树根执行命令。使用 `git rev-parse --path-format=absolute --git-common-dir` 定位主工作目录，按其中的配置和现行清单接手。实测代码与来源按实际执行树核对。不要在各树复制个人资料或重新绑定。

个人模式仅查看用 `delivery next --id R03 --brief`，明确接手用 `delivery next --id R03 --resume`。将 R03 替换成实际编号。按索引读取对应的 SPEC.md 和 CHECKLIST.md。换机需另行恢复个人目录，原会话需有相应访问权。共享模式的 record、health 和 migrate 不适用于个人模式。

Agent Foundry 个人项目也使用上述工作台。能力矩阵读取 docs/agent-quality 下的 behaviors.csv 和 capabilities.csv，资料映射只展示本机 .delivery/reference/agent.json 的脱敏迁移基线。能力引用、原始失败、同轨迹评分和正式实测分开核对。安装和升级保留项目绑定及资料模式。

## 共享与本机范围

仓库仅维护项目契约、活动清单、规则、目录映射与业务停点。可用 continueFrom 登记从原件逐字引用的 action、basis、stop，首次 bind 时校验。后续变更仍需核对并 align，个人停点不自动写回仓库。新环境缺基线时先查原件，不能继承其他人的验证或授权。

用户数据目录取 XDG_DATA_HOME，缺省为 ~/.local/share。项目在根目录 .delivery/state/local.json 登记本机资料。文件由本人维护，权限 0600。target、project、scope 必须匹配，另可填 checks、calls、related、receipts（仅 @ 文件名）、receiptVersion、evidence（按任务 ID 提供定位字符串）。这些字段只补充本机观察，不改变共享目标、主线和验收判据。新配置不向仓库写会话或个人回执。新的本机检查和调用统计可引用 .delivery/evidence/ 下的脱敏文件并核对摘要。旧证据以 work/ 开头时仍从仓库父目录定位。按 E- 编号在.delivery/evidence/index.json 查询原始位置，未登记的编号仅为历史索引。原始记录留在本机，缺件或换机须重新核实。禁止提交本机状态和生成的页面。

## 共享模式日常工作

1. 从项目根运行 `delivery status`。先核最新指令和现场差异，再按输出的相对路径及行号读取适用范围。任务提示是定位线索。未给具体方向时根据有效优先级、未结承诺和依赖选下一步。说明用户收益、验收依据、红线和停止条件。无授权只读，不能靠接手续权。
2. 开工核实分工。多会话写入先 claim，写前核实仍持有认领，完成 release。独立需求先查重。补充、缺陷沿用原项，插单记录实际中断的目标、停点和恢复条件。插单结束仅提示符合条件的有效项。自检或用户要求对齐时核实范围，不做实时广播。局部恢复不能解冻其余任务。
3. **由 Codex 主动维护**。在决定、验收、失败、切换或完成时原位更新项目原生 Spec 和 Checklist，已有编号不转录。维护 .delivery/project.json 中受影响的 focus 定位和下一步，移除已撤任务和失效引用。已明确决定直接按授权维护，仅待议部分评审。检查失败和未验不能写成通过。证据按项目约定保存，复用唯一引用。相关决定造成的来源差异经核对后用 align 标记，不可无依据接受整批变化。
4. 需要查漏时运行 audit，从独立的现行规范集合、附件、未编号增量对比活动清单。核对同编号改义、无任务、失败漏记、无证通过和旧项回流。工具只识别已登记源及结构化记录，人工核实未登记文字、真实版本与证据。无理由消失标待核，不自行恢复或取消。明确撤销移出活动范围和分母，暂停保留。取消方案不取消业务目标。重新核验受影响范围，不重跑无关项。
5. 复盘功能收益、反例、退化及下一步。无新依据就停止当前尝试，必要前置写返回条件。修正现行入口。只在明确交出或另有归档要求时按项目契约集中核对一次，核验项目归档副本后清理指定的过期材料，保留原始失败。日常不主动读档、不发布。无正式包的接手从当前清单、版本、修改、认领和最新同范围证据恢复。缺件明示，失联不接管。

## 命令

从相应框架发行目录安装。Delivery Foundry 运行 `python3 delivery/flow.py install`，Agent Foundry 运行 `python3 scripts/delivery/flow.py install`。在项目根运行 `delivery --version` 核对版本，`delivery guide` 查阅匹配的说明。共享模式的绑定、认领、记录与对齐等操作通过标准输入接收 JSON，查询和看板命令直接使用命令行参数。仅执行可信本机项目，先审阅配置，禁止写入凭据和原始业务日志。

- delivery bind < 项目映射.json。必填 project、framework、goal、scope、limits 字符串列表、specs 相对路径列表、checklist 相对路径。可选 rules 路径列表、catalogs 路径到表格首列 ID 正则或 behavior 的映射、focus 数组（id/title/status/anchor/next，anchor 为清单唯一定位短语，可补 restore/owner/evidence/stop）、receipts 受信相对路径列表、coverage 已知范围说明。首次只在核实权威来源后执行。登记包含 AGENTS.md 入口和本地摘要。detach 移除绑定，保留业务材料。新机重新 install 并复核来源，缺基线时不声称完整。数据默认在 ~/.local/share/codex-delivery。活动索引按需重建。
- delivery status 或 delivery audit --id 编号。delivery align 接收 stamp、files（已核实的相对路径列表）、decision（决定依据），只确认指定差异。回执 JSON 对象或数组需 project/scope/id/run/result，失败为 failed。仅登记同批次稳定输出，版本、数据、环境变化要更换 scope。真实证据仍按原项目指引核实。
- delivery claim 接收 id、owner、area（共享模块或契约标识数组）。同机同一 Git 仓共享认领。保存返回 token 用于 record 和 release，release 接收 id、token。takeover 另需 previous 原认领 token、decision 明确接管依据、checkpoint 核实过的现场停点。由集成者核实合入版本，进度不自动跨树合并。工具不能阻止外部直接编辑。
- 原生条款在原处维护。仅项目允许追加条款时可用 delivery record。传最新 stamp 以及 op。new 需 title、criterion、decision、owner、next，按标题生成稳定 ID，写入首份 Spec 和活动清单。后续传 id。progress 更新 next、reason、stop、owner、status、reviewed（已核失败运行号）。已撤项不能凭旧指令重建。用户明确重新提出同名需求时，new 另传 reopen 为已撤 ID，decision 引用新决定。pause 传 restore、decision，resume 需 decision。change 修改 criterion、decision，cancel 传 decision。fail 和 accept 需 evidence（项目内证据文件）、version。accept 另需 oracle 和 integrated 为 yes，仅在人工验证当前集成版本和独立判据后使用。如有认领附 token。提交前重读 stamp。原生项目不允许追加时不用 record。
- 交出优先使用 session-handoff。缺工具时按项目要求核对一次归档，再用 delivery handoff，传 stamp、可选 out（缺省在 .delivery/handoffs/ 创建独立目录，也可显式指定工作区外新目录）、note（已验与未验、版本和本地修改、停点、分工、缺件、下一步）、files（只列明确获准的脱敏证据，可点名 .delivery/evidence/ 下的单个文件，不能附定位表）、missing（已知缺件）。delivery receive 传 out 核实摘要和现场。摘要不证明来源可信。跨机另经可信渠道核对入口和清单。交接不代表业务通过。
- 宪法原文由项目配置的 constitution 数组指定。每项用 file 指向 rules 或 specs 中的现行文档，heading 填唯一二级标题（不含 ##），kind 取 goal（目标）、main（展开的红线）或 detail（折叠的依据）。只选可展示的章节。标题缺失、重复或章节为空时停止发布。调整指令在 Codex 执行，维护后按授权重新生成快照。
- 回执与项目按 project、scope、version 匹配。多环境项目在配置和回执中同时声明 environment，或让 scope 唯一标识环境。环境不符不借用，缺少一侧标识先核实。
- 共享模式使用 delivery publish 项目路径 --out 项目路径/.delivery/dashboard/index.html。仅按用户授权发布，先核实映射、证据、脱敏范围。delivery verify 使用相同参数。快照离线可用，不连接业务系统，页面截至时间非实时。验证失败时停止分发，撤下包含已清除资料的快照。重新核实再发布。发布后核对已知范围、项目身份及复制文本。

## 共享模式的证据与范围

- 出现旧模板、验收放宽或补丁反复无收益时，要做一次实际的只读方案选择，解释保留的保障、反例与返回主线的条件。只给测试计数不构成交付。
- 现有项目可用 retired 映射明确退出编号到决定引用。仅对已核准的范围使用，不把暂停移出。默认只渲染现行条款。checks 可登记已脱敏的工程回归摘要（title/result/version/evidence/sha256），不折算业务通过。先读原回执再登记文件 SHA256，缺摘要、缺件或内容变化只令该项待核。证据路径默认从仓库根定位，work/ 从仓库父目录定位。摘要相同仅表示文件未变，版本与适用范围仍需独立核实。来源或证据变化时先核实再更新。支持 dependencies 按编号或 * 列出影响该结论的输入文件，记录验收时保存这些输入的摘要。未声明时保守对照 Git HEAD，未提交的输入必须显式登记。工具不会解释自然语言或推断关联模块。
- 失败回执带 version、detail、owner。version 对应任务 version 或接入映射 receiptVersion，来自同版同范围才转为失败。以 @ 开头的回执相对项目 .delivery/state/，不复制原始回执到仓库。换机缺此文件时标缺件，先恢复或按项目决定撤销对应登记。仅明确核过的运行号写入 reviewed。其他版本的历史结果只作待核提醒。
- 配置或原生清单变动后查看 status，在核对决定和受影响项后用 align 对齐指定来源。仅变更已登记停点时 files 使用原生清单相对路径。不要用对齐消除未经审查的差异。交接前核实原生清单、验收索引、失败历史和未提交变动。清单为主，页面只有获准发布时更新。

## 绑定与共享模式操作

新项目从 AGENTS.md 和 .delivery/project.json 进入 docs/CHECKLIST.md。先安装对应框架。首次接入在项目根核对原件后执行 `delivery bind < .delivery/project.json`。没有项目映射时用 delivery --framework agent bind 或 delivery --framework delivery bind 显式选择。首次 bind 校验原件并建立本机来源基线，可能补写项目规则、忽略项和操作 Skill。已有基线缺少范围摘要时，先读原件再用 align 补齐。install 遇不同版本会停止，试用可设置独立 XDG_DATA_HOME 和 XDG_BIN_HOME，后续命令使用同一目录。

- 仅说继续时，status 的 main 是按已核 focus 顺序选出的可执行候选。必须按用户最新明确决定、当前规则、有效 Spec、原清单和实际修改复查。无候选先看 alerts。focus 只投影需要展示的原文，按原件定位，不把目录行当完成率。多范围用独立稳定子项 ID，保留原编号、适用版本与证据。未编号承诺用原文定位，非唯一先核。删除行不自动取消。对规则和未编号增量的影响由 Codex 逐条判断，只有受影响的结论重验。
- 同名的独立目标在 new 加稳定 objective，补充用 change，原缺陷用 progress 保留原 ID 和失败。咨询只读。claim 可加 part 区分同需求的独立工作，area 使用规范化的相对模块路径或共享契约标识。整项与子项、父路径与子路径互斥。release 用返回的完整 id。各自更新独立子项，核实际集成并结束子项认领后才能验整项。关联不等于认领。
- 原生 focus 支持 hold（暂不可推进）、layerClosed（已证本层止步）、impact、result、gap、choice 与 options（含影响的选项列表）、archiveCandidate、resumeReady。只在已核适用条件后填写布尔值。暂停需 restore，恢复必须有明确决定。评测失败、工程修复和真实用户收益分开。合法直答和模型自主表达必须保留。对照实际可见输入、可用路径、纠错机会、调用回执、执行和最终交付，供给充分且系统履约才归模型，缺终态先查同版记录。收益未证则保留失败和未交付责任，不重复追分。
- 待验须有本项 oracle、version、evidence。Codex 实际读过回执并核对同版同范围后，原生项在 align 传 files（含主清单）和 verified（仅本次核准的 ID 数组）。结构化项用 progress 加 status=待验 和上述字段。缺证留在明细。dependencies 精确登记受影响输入，scopeVersion 标识口径变化。无显式输入时跟踪提交与本地差异。审核过的证据摘要只能证明内容未变。验收、归档分别决定。暂停、暂缓和认可局部范围不能消除其他承诺。
- 任务会话仅写入 .delivery/state/local.json 的 threads 对象，键为任务 ID，值为会话记录。禁止在共享映射或清单中写入 thread、localEvidence 或个人定位。只在按主机与 ID 回读任务后填入 verified、repo、task、host、id、title、scope、checked。只证明讨论时标 related，失效时撤销 verified。项目级讨论放入本机 local.json 的 related 数组，沿用上述字段并设 related 为 true，省略 task。总览与会话页独立显示，不计作认领。无标识不填。本人本机展示，禁止分发。calls 用 label、count、source、detail、sha256 指向同一范围实测，source 与检查回执使用相同定位规则，任一来源失效则整组待核，corrections 用 old、current、source 对照已纠正指导。不得填示例值。
- Dashboard 五页只预览或复制。交出给原会话，接手给新会话。独立评审和查漏只读。粘贴指令时核对 target、repo、project、checklist、stamp 和实际工作树，过期先看差异。切换项目或对象不得继承决定。默认不刷新。历史正文退出入口后，单独撤下含旧指导的快照。

### 显式自查与迁移

仅用户实际发出专项处理要求后，由 Codex 对照原件在项目根准备 JSON 输入。health 与 migrate 分开，均从 status 取 target、repo、project、checklist、stamp。默认预览，不写入。执行时另加 apply=true、action（与命令相同）和 decision（本次依据）。预览不授予写入权限。错误目录、绑定冲突、过期指令不得自动换仓重试。

health 的 operations 是已逐项核准的处理动作。每项填写 file、sha（原文 UTF-8 SHA256）、reason 和 action。correct 传唯一 old 和非空 new。archive 仅已结资料，传 closed=true，混合文件另传唯一 fragment。duplicate 只删除无独有信息的废弃件，另传 closed=true 和内容完全相同且不修改的 keep。先检查默认检索、代码、测试、交接和文档依赖，保护唯一证据、在用约定与失败。工具只处理项目入口、文档和仓内评审配置，不改业务代码、不改清单路径。归档索引在 .delivery/archives/index.json，回执和副本在 .delivery/archives/日期/批次/，receipt.json 记录来源、决定、校验值与移除情况。复查整份原位置消失或旧段消失且有效片段仍在。未核来源保留，按新现场重算 operations，无差异不新增记录。

migrate 仅另获授权后使用。先保全未提交差异和旧清单，逐项查验收范围、条件、反例、历史引用和缺件。命令复制原文并重定位 Markdown 相对链接、仓内入口和绑定，保留原件。未支持的外部工具、本机评审配置、非标准链接和历史定位先独立核对。遇冲突保留原入口，不强行重试。切换后核对 focus 和证据，按原件修订必要摘要并 align，再对照 status、独立评审、其他工作树、接收与快照。普通收尾不执行此流程。

### 从原文恢复

缺主线或多项并行时，先用 audit（可加 --id）看原生行号、未映射候选和待核差异，读最新决定、未编号段落、相关回执与红线。由 Codex 判断哪个子项仍有收益、暂停或受阻，不能按绑定顺序、勾选或最近会话猜。已有授权才可用 align 持久化定位。files 含活动清单，continueFrom 的 action、basis、stop 分别引用行动、范围依据、停止条件的唯一原句。默认取活动清单，跨文件用 {"file":"AGENTS.md","quote":"原文摘录"} 指向登记来源。工具只核出处、版本与已知冲突，不替人解释语义。定位不改变验收，范围变化后重新核对，显式传 null 可撤销定位。无写权限时直接引用原件说明判断。
健康自查预览的 findings 只列相同正文与未解析链接线索。核查实际入口、重复件依赖和原始失败后再决定操作，不按线索自动删除。活动条款不得借清理移出。
纠正活动入口、主清单或规范的局部错报，correct 的 basis 提供回执 file（仓内相对路径）、sha（文件 SHA256）与 quote（唯一摘录）。执行者核其真实语义，工具校验定位与版本，不能据此自行宣告通过。清理前还需核外部依赖、动态拼接及未覆盖类型的引用，静态命中只用于阻止误删。

### 并行开发与接手核对

同一仓的关联工作树有有效认领时，status、receive 及看板核对分支相对共同基线的实际改动。认领范围内的待合入文件见 pending，分树共同修改且内容不同的路径见 overlap。工作树失联、同名文件分歧或未解决的 Git 冲突都先核证。分支代码变化会使旧包过期，即使 HEAD 未变。未跟踪且被 Git 忽略的文件和未登记的其他工作树不在此核对范围内。文件一致仍需执行同输入反例和集成回归。

分工完成后核对实际合入文件，再从原树 release。保留未集成分工。确系放弃或已人工整合而内容不同，先在原件保存处置及证据，release 提供 decision 和 checkpoint，不能代替验收。冲突必须先解决。未登记的失败回执要从项目测试入口自行核对，缺证不借用旧结果。

实际因插单打断时，pause 给出 reason、restore 和决定。仅当唯一恢复前提是某项验收，可用 resumeAfter 指向该活动项 ID。证据失效、插单未验收或另有暂停条件时不自动提示。提示仅供核实，不自动恢复或接管。

隔离切片有完整实测清单时，record 的待验或验收可提供 inputs，列出本次实际覆盖的项目相对文件路径。包含实现、测试和影响结果的本地依据，取自已核对版本的运行记录，不能以回执自身替代。它与项目 dependencies 合并，不能省略已有依赖。无法枚举完整范围时保留默认提交及工作区差异核对。验收仍需同版回执和明确范围，另一个任务增加证据不应使已核输入不变的切片重复验收。

### 从已有 Git 分树开工

关联工作树缺少接续说明时，在该树根目录使用下面的开工提示。已有 AGENTS.override.md 时保留原件，按授权合入提示，不能覆盖。无权限改分树时将相同提示作为新会话的工作目录说明。不要复制权威绑定、清单或审批结论。

<!-- linked-worktree-entry -->
请先读本树 AGENTS.md 和适用模块规则，保留其全部约束。当前是 Git 关联工作树。活动清单路径、最新决定和分工须从权威检出核实。先执行 git rev-parse --path-format=absolute --git-common-dir，普通主检出的 .git 所在父目录是权威根。读该根的 AGENTS.md、.delivery/project.local.json（缺省用 .delivery/project.json）及其中 checklist 指向的原件。在本树执行 delivery status 核对差异。分树旧清单只作线索。没有唯一主线时先对照权威清单页首和各节决定，比较候选各自的授权、优先级、依赖和最新进展，说明先后依据。章节顺序和绑定摘要不代表用户优先级。权威根、绑定或工具不明时报告缺口，不自行新建或接管。实际改动与集成分别核实。
<!-- /linked-worktree-entry -->

## 共享模式的项目本机资料

安装会创建用户命令 `~/.local/bin/delivery`（可设 XDG_BIN_HOME）。确保该目录在 PATH 中。每个项目在根目录执行 `delivery status` 和 `delivery dashboard`，首次按命令生成，过期时核实来源后执行 `delivery dashboard --refresh`。无桌面加 `--no-open`。页面在 `.delivery/dashboard/index.html`，快照只包含本项目。无需服务。不要公开本机页面。

在 .delivery 中仅共享 `project.json`。根 .gitignore 需要依次包含 `/.delivery/*` 和 `!/.delivery/project.json`。禁止强制添加本机资料。常规检查和上下文检索跳过其余子目录，包括 state、dashboard、archives、handoffs、tmp 和 evidence。仅在有依据时读取指定的脱敏回执或原件。Git 忽略不是备份，清理、换机或重新克隆前另行备份这些目录并核对摘要。

迁移绑定前确认没有活动认领。备份原绑定及用户目录的 trees、projects 和旧归档，保留原件。按原项目、target 和 scope 逐项核对后把共享绑定转入 project.json，基线、local.json、回执放入 state，证据定位表放入 evidence/index.json。核实归档回执及摘要后按原相对路径复制到 archives 的独立批次。更新项目规则后仅对实际变更的来源执行 align。核对状态、原始失败、归档和看板后再停用旧入口。遇冲突不得覆盖。

本机证据仅用于核对、回执和获准交接。共享验收操作使用仓内可复核的脱敏证明，不能把私人记录写进共享验收结论。

## 项目级 Skill

首次 `scaffold.py init --apply` 或个人项目的 `bind` 安装三个独立副本。已绑定项目在根目录执行 `delivery skills` 预览，`delivery skills diff` 查看项目与框架文本的差异，`delivery skills sync` 同步本项目。安装或回退工具不扫描项目。升级工具后逐项目同步，不需要重新绑定。

- `$delivery-new` 从当前讨论登记独立需求，先查重，待定方案留在 Spec 中，默认不开工。也可发送 `/delivery-new` 或「把刚才讨论的内容新建为独立需求」。
- `$delivery-check R03` 核对当前范围和进度，保留轻量检查的会话差异。对话简写为 `/delivery-check` 或「检查需求」。
- `$delivery-update R03` 按证据维护当前进展。可发 `/delivery-update R03` 或「更新清单 R03」。斜杠写法是项目消息约定，客户端未转发时使用 Skill 选择器或自然语言。
- 直接审阅和修改 `.agents/skills/delivery-new/SKILL.md`、`.agents/skills/delivery-check/SKILL.md` 与 `.agents/skills/delivery-update/SKILL.md`。三份文件及仅含发行内容摘要的 `.agents/delivery-skills.json` 随项目管理。不要把本机标识、会话记录和业务证据写进 Skill。保留名称和目录对应关系。修改后在项目根新会话复核加载路径和行为。
- 同步时 install 表示首次安装，current 表示与发行文本一致，upgrade 表示原副本未经修改，可安全更新。modified 和 deleted 保留项目选择，按 diff 审查后手动合并；恢复为框架原文后再同步即可跟随框架。无记录的同名目录、根 Skill 目录中重名声明、同名个人安装和目标链接会阻止写入。不要通过删除别人的 Skill 解决冲突。

## 个人需求工作台

个人需求在主仓和各关联工作树根均可用 next --resume、update、trial、capture、finish 和 lint。交付资料统一读写主仓，实测脚本及报告相对实际执行树定位。每项 update 使用该需求的 revision，其他需求的进度变化不阻塞本项。发生同项冲突时复读差异，不盲目覆盖。

个人项目首次在主仓运行 `delivery manage enable`，之后直接打开 `.delivery/dashboard/index.html`。用户级 systemd 在回环地址等待连接，浏览器打开时唤起本项目的 Python 工作台，无请求 180 秒后进程退出。需要正在运行的 Linux 或 WSL 用户会话。入口含本机访问凭据，不分享、不上传，换机后重新启用。用 `delivery manage disable` 移除本项目启动配置和入口，保留需求与证据。

项目通过 `delivery-new` 登记新需求，通过 `delivery-check` 核对现行需求，通过 `delivery-update` 维护开发进展。详细步骤以项目 .agents/skills 中对应的 SKILL.md 为准。

日常用 `delivery update Rxx` 核对原件和 revision，向 `delivery update Rxx --apply` 提交变化。仅改摘要或下一步可先用 `delivery update Rxx --brief`。管理操作用 `delivery manage list` 和 `delivery manage apply`。

已有子项可同批传 `"progress":[[1,2,false,"首次导出漏行，修复后双页通过，仍缺空页。见回归记录第 3 项"]]`。主项号和子项号从 1 起，最后两项为完成标记和当前依据。保留关键失败、修复、复验范围及未完成部分。用 readback.verifiedSteps 对照保存结果，openSteps 区分有无依据的未完成项。增删改名另用 groups，index 从 0 起，steps 传该组全部子项。范围重排另用 reframe。不可混用。按需用 `delivery update Rxx --step 1.2` 查看当前和被替换的依据。

需求详情点击五个阶段查看对应内容，点「需求概览」返回。页面可见时每四秒检查本机版本，恢复焦点也检查。资料有变化才重新加载，编辑中保留草稿并提示冲突。页面不读取对话或替开发会话登记成果。正式浏览器验收先按项目 Skill 使用 `delivery trial`，用 `delivery finish Rxx` 核对证据缺口，业务验收由负责人确认。

个人模式下新建需求由索引及相应目录核验，align 的 continueFrom 可引用对应子清单和 Spec 的唯一原文。已收起需求先恢复再决定是否接续。与认领重叠的修改由原持有人用 apply 在标准输入中提供认领凭据，覆盖所有写入路径。发生进程中断后用 manage list 检查恢复结果，若有外部冲突先核实原件。

按目标新建时自动生成以下 Spec 结构。直接维护原件时，每条用 `### 业务需求 · 简短标题`，下接单行「现状：」「期望：」「关联验收：」。引用验收原文唯一开头，多项用「 ｜ 」分隔，同项可共用。已有阶段用「关联阶段：」同样引用。共用回归可另列「配套验收：」。有实际例子时写「场景示例：操作 ｜ 预期结果」，多行可切换，仅说明期望。无需编写模拟代码、另填表或重复取证。核对 needReview，失效、歧义和遗漏由执行者比对原件补齐，不改验收标准。

负责人视角先说明使用场景、交付目标、实测结果、待核风险和下一步。个人需求 Spec 可用「使用场景：」「交付目标：」，清单头部可用「实测结果：」「待核风险：」，各占一行。主项在原标准后可加「 ｜用户目标：」及简明说明。delivery next --id 按需返回 owner。delivery update 可随 revision 更新单行 outcome、risk、next，不能借此变更原标准。页面展开目标查看原标准和开发依据。
显式更新会复查旧清单是否需要补齐。可随 revision 传 goals 数组，每条含从零开始的 index 和单行 goal。仅刷新说明时省略 groups，不修改原标准、勾选或开发依据。

### 按真实环境汇总同一需求的实测

默认沿用实测名称前缀。需要合并多个场景时，先读 `delivery update Rxx` 核对实际取证条件。用 `delivery update Rxx --apply` 传当前 revision 和 `"trialEnvironments":{"只读联调":[1,3],"本机隔离":[2]}`，按从 1 开始的原序号完整分配正式实测，每组只归属一个环境，不含调研。含明确排除项时仍需 scopeReview。修改实测范围或用途后另行配置。传空对象恢复默认。

分组绑定完整实测名称，保留原回执和历史，不改变结论。新增未归类的实测显示为“未分组”。启用后工作台默认查看全部环境，实测组和验收主项分开统计。单环境不计未安排的主项，业务验收始终按原清单勾选。

### 从当前会话新建独立需求

在个人项目讨论需求的原会话中说「把刚才讨论的内容新建为独立需求」，也可调用 `$delivery-new`。看板支持手动新建。

1. 运行 `delivery new` 只读查看活动需求、填写结构和 `revision`。核对范围是否重叠。
2. 用 `delivery new --apply` 从标准输入提交 JSON。将示例的 `revision` 换成预览值，`spec` 写背景和范围，省略一级标题。
3. 核对返回的 `needReview` 和看板。每张卡对应一个可独立判断的用户目标，卡内各场景分别验收。一对一分组提示仅供复核，不强制合并。

```json
{
  "revision": "预览值",
  "title": "按仓库查看库存",
  "spec": "库管员在库存列表核对自己负责的仓库。",
  "next": "核对仓库范围和验收条件",
  "needs": [{
    "title": "只看所选仓库的库存",
    "problem": "多个仓库的库存混在一起。",
    "goal": "选择仓库后只显示该仓库的库存。",
    "checks": [
      ["切换仓库", "从甲仓切到乙仓，与乙仓台账对照", "明细和合计均与乙仓台账一致"],
      ["选择空仓", "从有货仓切到空仓", "明细为空，合计为零"]
    ]
  }]
}
```

每条 `checks` 依次填写场景短名、操作与对照、可核实结果。同一目标内短名唯一，不能含全角竖线。跨目标三项内容完全一致时共用一条验收。目标内可加 `examples` 字符串数组，每条写「操作 ｜ 预期结果」。只需平铺清单时，顶层用 `checks` 字符串数组替代 `needs`，不带 `choices`。

有待取舍的问题时，在 `needs` 同级提供 `choices`，每行写成 `["问题", "建议及理由", "不同选择的影响"]`。程序自动编号。已明确的决定直接记录，待查事实写入正文的 `## 待核对`。

一次写入索引、Spec、Checklist 和当前会话关联，按目标生成验收模板。缺少当前 Codex 会话标识、名称重复或版本冲突时停止写入。需求初始为待确认，验收均未勾选。新建不会启动开发、覆盖或合并已有需求、恢复资料或对齐基线。

### 阶段性交付

阶段新受阻、实测从通过退回或单独更新风险（可同时改下一步）时留意保存回执 considerTradeoff，按实际代价、用户风险及替代证据判断是否需要负责人选择。需要时主动说明，并随 update --apply 提交 tradeoff，含 scope、evidence、cost、risk、remaining 五个单行字段，可用 items 关联主项编号（从 1 起）。按 remaining 记录暂缓范围和恢复条件。review 提示先核对原决定的适用性，不自动重开。仅负责人在工作台需求概览决定本次是否阶段性交付。继续保留失败、未验项和原验收条件，不自动签收或发布。具体操作见项目 delivery-update Skill。

### 补证与非页面实测

已有结果只补定位可在实机自测点「补充引用」，或随更新传 `"trialRefs":[[1,"核数记录第 3 行"]]`。不改原始结果和回执。浏览器和有截图要求的项仍须留图。纯非页面场景单列 `[非页面] 环境 · 验收短标题`，按原版本、操作、预期实测后运行 `delivery trial Rxx 主项序号 实测序号 file 项目相对路径` 登记脱敏的独立文件，最大 8 MiB。用返回的回执登记实际结果，核实文件内容和 `delivery finish Rxx`。缺证、工具故障、脚本异常不自动判定业务失败或通过。

个人模式开工前细化计划时，保存回执会优先展示适用的 `planningReview`。有依据且获准的遗漏直接补齐，暂不能补的说明原因和后续安排。实测齐全后仍须按原目标核对受益范围，少数成功样本不能代表整体。按用户本轮要求核对待决建议、阶段、主项拆解和自测关联。用现有入口、样本与判定依据检查能否落地取证。提示不要求每项都拆解或提前实测，也不改变验收标准。

收尾时按字段读取原有保存回执的 `considerTradeoff` 和 `delivery finish` 的 `closeout`。可行的替代验证先做，仍需取舍时主动说明选项、代价、风险、补验条件及对评审、提交、部署、业务验收和发布的实际影响，由负责人决定。按选项说明能解除什么、剩余阻塞与风险、能推进到哪一步。开发子项与实测分别核对，结合已有失败记录判断影响。已有明确指示不重复问，暂缓不改变验收标准。

### 有条件通过

负责人明确暂缓某个未验条件后，执行会话按原话登记。支持完整多行原话或选项卡实际提交的完整答案，无需再点一次确认。绿色「有条件通过」计入实测通过数，保留补验条件与原始部分通过记录。同组还有其他缺口时，只有已暂缓的条件标绿，整组保持部分通过。证据失效或实测范围变化时重新核对。业务验收、签收和发布仍各按原流程执行。

### 资料位置与实测摘要

外置个人目录迁回主仓后，原入口只转发常规命令。确认工作区身份、停止旧写入、核对切换后的差异和附件，再将旧资料完整移入私有备份。旧位置只留只读的个人绑定及不可写的附件目录。不要向旧路径复制新文件。取证从实际代码工作树发起。

正式实测变化后，已有的测试验证、风险或实测结果摘要若未随本次更新核对，`summaryReview` 标出待核字段。按原证据随更新带回仍有效的字段或修正过期内容。只补引用不触发，不改变验收、决定或取证状态。工具无法判断文字是否属实。

取证工作树只记录命令执行位置。已有构建或部署依据时可随 `update --apply` 提交 `"trialTargets":[["本轮 run 编号","实际版本或差异摘要","脱敏报告定位"]]`。编号取回执中“实机”后的值或取证输出的 run。只关联该需求该场景最新一轮，不覆盖不同版本，也不能代替缺失的回执。无依据时不从提交号或计划模板推断。

### 修复与本次验收范围

保留原实测行、失败、缺图和完整分母。另组复验确实覆盖原失败的全部条件时，随正常更新传 `"trialScope":{"fixed":[[1,3,"同入口、同范围已复验，原差异消失"]]}`，序号从 1 起。复验须有本轮有效通过凭据，原组有回执时还须同一主项、顺序正确。缺原回执要能核实更早的失败快照。核对实际版本、范围和断言，部分修复仍保留阻塞。

负责人明确移出本次范围时复用原话，传 `"trialScope":{"excluded":[[2,"本次不含跨环境验证，保留后续安排"]],"quote":"负责人完整原话"}`。跨会话附关联 thread。仅当决定已完整回答待定建议，才在对象内附 resolvedProposal，值为原建议的 scope 全文。仅收起该建议，不代签收。工具核对来源，语义和范围由执行者核实，已决定的不重问。可合并 fixed 与 excluded。未验条件暂缓仍用 defer。

trialHistory 仅作追溯，不重复计入当前通过或失败。原记录、模板、验收标准、复验或取证轮次变化后重新核对。有效范围没有正式实测时不能签收。

### 计划覆盖与逐项验收

同一主项下，先核对实际版本、环境、操作、预期与结果。`reuse` 只列出待执行计划和可能复用的通过组序号，不能凭名称认定覆盖。随正常更新传 `"trialScope":{"coverage":[[1,[2,3],"已核对的条件","仍缺的条件"]]}`，组序号从 1 起。仅在全部条件有证据时将剩余字段写成空串。文件不能替代页面验证。原失败用 fixed，已明确的范围决定用 excluded，原计划不改写为通过。已覆盖计划不重复计数。证据、标准或关键模板变化须核对有效性。

`reviewableItems` 列出可先验收的主项。只有本项已有有效通过凭据、相关实测与开发子项均无缺口时才提前开放，负责人从工作台确认或反馈。其他主项和整体签收保留原门禁。不要代签，不重复取证。可自行补齐的先补，剩余需要额外成本、授权或改变范围时，主动说明能交付什么、仍会影响谁、继续验证的代价和建议，由负责人决定。

### 分项结果

新需求把可独立签收的业务结果分别写入 checks。已有主项混合多种验证时，保留原编号、标准和证据，按独立结果分列。简单需求无需额外登记。

先用 `delivery update R03` 获取 revision、主项和实测组。核对已有证据后，将下列结构作为 JSON 从标准输入传给 `delivery update R03 --apply`。替换编号和示例内容，按同一结果名增量更新。分项在实测和模板保存后单独登记。

```json
{
  "revision": "从目标需求读取",
  "results": [
    [1, "核心业务", "打开已保存文件", "已验证", "正式入口，单文件样本", 2],
    [1, "技术验证", "并行读取不串数据", "部分验证", "已验证两路并行，尚缺跨账号对照", 3],
    [1, "专项场景", "跨日恢复", "待验证", "尚缺跨日记录", 4]
  ]
}
```

主项和实测组从 1 起，实测组须唯一对应同一主项。状态可选已验证、部分验证、未达标、待验证、待取舍。已验证须有有效通过回执，或对已实测的独立结论在第七列引用 `.delivery/evidence/files/` 下的脱敏报告。先核对版本、入口和实际范围，样本不能外推到全量。

负责人在工作台可确认或撤销单条已验证的核心业务结果。分项意见、主项确认和整体签收分别记录。依据变化后只复核受影响的结论。任何类别的未达标和待取舍都保留阻塞。

交付先说用户能用什么、还有什么问题。可自行补齐的继续做。需要取舍时说明影响、建议、代价、决定后的剩余阻塞和能推进的阶段。已有明确决定按原范围处理，不重复询问。
