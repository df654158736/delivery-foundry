import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import subprocess
import sys
import shutil
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "delivery"))
import flow
import maintenance


def model(root):
    return maintenance.personal_model(flow, root)


class RequirementsBoard(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        folder = self.root/'.delivery/requirements/R01'
        folder.mkdir(parents=True)
        self.index = self.root/'.delivery/CHECKLIST.md'
        self.index.write_text('| R01 | 示例 | [Spec](requirements/R01/SPEC.md) | [Checklist](requirements/R01/CHECKLIST.md) | AC01 |\n')
        (folder/'SPEC.md').write_text('# 示例\n\n目标')
        self.check = folder/'CHECKLIST.md'
        self.check.write_text('状态：待复验\n下一步：核对\n## 验收项\n- [x] 本机\n- [ ] 实机\n## 证据与决定\n- [x] 旧结论\n')

    def test_business_needs_follow_originals_and_report_gaps(self):
        source = """### 业务需求 · 保存
现状：反复填写
期望：恢复上次选择
关联验收：保存 ｜ 权限
关联阶段：读写
场景示例：重开 ｜ 显示原选项
### 业务需求 · 分享
现状：无法转发
期望：同事可见
关联验收：分享 ｜ 权限
配套验收：兼容"""
        checks = [[False, x] for x in ("分享成功", "权限隔离", "保存成功", "兼容旧版")]
        view = maintenance.business_needs(source, checks, [["读写配置"]])
        self.assertEqual([], view["warnings"])
        self.assertEqual([2, 1], view["items"][0]["checks"])
        self.assertEqual([0, 1], view["items"][1]["checks"])
        self.assertEqual([3], view["shared"])
        self.assertEqual([["重开", "显示原选项"]], view["items"][0]["examples"])
        checks.reverse()
        self.assertEqual([1, 2], maintenance.business_needs(source, checks, [["读写配置"]])["items"][0]["checks"])
        broken = maintenance.business_needs(source, checks+[[False, "保存失败"]], [])
        self.assertEqual([2], broken["items"][0]["checks"])
        self.assertEqual([1, 4], broken["missing"])
        self.assertEqual(3, len(broken["warnings"]))
        self.assertIsNone(maintenance.business_needs("旧需求", checks, []))

    def test_business_needs_preserve_actual_acceptance(self):
        self.check.with_name("SPEC.md").write_text(
            "# 示例\n### 业务需求 · 交付\n现状：手动\n期望：自动\n关联验收：实机\n")
        t = model(self.root)["tasks"][0]
        self.assertEqual([1], t["needs"]["items"][0]["checks"])
        self.assertEqual([[True,"本机"],[False,"实机"]], t["checks"])
        self.assertTrue(any(x["code"]=="requirement.links" for x in
                            maintenance.lint_task(flow,self.root/".delivery",t)))

    def test_history_excluded_and_no_private_state_required(self):
        view = model(self.root)
        self.assertEqual([], view['threads'])
        task = view['tasks'][0]
        self.assertEqual((1,2), (task['done'],len(task['checks'])))

    def test_duplicate_id_fails(self):
        self.index.write_text(self.index.read_text()*2)
        with self.assertRaises(ValueError):
            model(self.root)

    def test_archive_requires_evidence_and_checks(self):
        text = self.check.read_text().replace('待复验','已归档')
        self.check.write_text(text)
        with self.assertRaises(ValueError):
            model(self.root)
        text = text.replace('[ ]','[x]')
        self.check.write_text(text)
        with self.assertRaises(ValueError):
            model(self.root)
        self.check.write_text('归档记录：样例记录\n'+text)
        self.assertEqual('样例记录',model(self.root)['tasks'][0]['archive'])

    def test_private_fields_and_invalid_dates(self):
        state = self.root/'.delivery/state'
        state.mkdir(parents=True)
        path = state/'threads.json'
        entry = dict(id='1'*36, tasks=['R01'], name='会话', basis='标题',
                     archived=False, date='2026-12-24', private_notes='不应输出')
        path.write_text(json.dumps([entry]))
        self.assertNotIn('private_notes', model(self.root)['threads'][0])
        entry['date'] = 'untrusted'
        path.write_text(json.dumps([entry]))
        with self.assertRaises(ValueError):
            model(self.root)

    def test_unknown_thread_target_fails(self):
        state = self.root/'.delivery/state'
        state.mkdir(parents=True)
        (state/'threads.json').write_text(json.dumps([dict(id='1'*36,tasks=['R02'])]))
        with self.assertRaises(ValueError):
            model(self.root)


    def bind(self):
        subprocess.run(['git', 'init', '-q'], cwd=self.root, check=True)
        (self.root/'AGENTS.md').write_text('start')
        config = dict(mode='personal', workspaceId='a'*20, project='Sample', scope='demo',
                      framework='Delivery Foundry', goal='example', limits=[],
                      specs=['.delivery/requirements/R01/SPEC.md'], checklist='.delivery/CHECKLIST.md')
        flow.save(self.root/flow.CONFIG, config)
        flow.bind(self.root, config)

    def test_agent_catalog_revision_and_identity(self):
        self.bind()
        folder = self.root / "docs/agent-quality"
        folder.mkdir(parents=True)
        path = folder / "behaviors.csv"
        path.write_text("id,rule,goal,no,variant,adjacent,case,ref\nA.1,B,C,D,E,F,G,-\n")
        old = maintenance.managed_revision(flow, self.root)
        self.assertNotIn("agent", maintenance.editor_view(flow, self.root))
        config = flow.read(self.root/flow.CONFIG)
        config["framework"] = "Agent Foundry"
        flow.save(self.root/flow.CONFIG, config)
        view = maintenance.editor_view(flow, self.root)
        self.assertNotEqual(old, view["revision"])
        self.assertEqual(view["agent"]["beh"][0][-1], "-")
        self.assertFalse(maintenance.framework_matches(flow, self.root))
        path.write_text(path.read_text().replace(",-", ",test_ref"))
        self.assertNotEqual(view["revision"], maintenance.managed_revision(flow, self.root))
        path.unlink()
        path.symlink_to(self.index)
        with self.assertRaises(ValueError):
            maintenance.editor_view(flow, self.root)

    def test_agent_optional_columns_and_scope(self):
        self.bind()
        config = flow.read(self.root/flow.CONFIG)
        config.update(framework="Agent Foundry", catalogs={"docs/agent-quality/behaviors.csv":"behavior"})
        flow.save(self.root/flow.CONFIG, config)
        path = self.root / "docs/agent-quality/behaviors.csv"
        path.parent.mkdir(parents=True)
        header = "行为,规则,目标,禁止,变体,相邻,线索,已核断言,尚不能证明,内部字段,补充断言,本地断言范围\n"
        path.write_text(header + "A,B,C,D,E,F,G,-,现场,private,ref2,本地\n")
        row = next(flow.rows(self.root,config))
        self.assertEqual(row["next"],"缺少断言引用")
        view = maintenance.editor_view(flow,self.root)["agent"]["beh"]
        self.assertEqual(view[0][7:],["-","ref2","本地","现场"])
        path.write_text(header + "A,B,C,D,E,F,G,ref1,-,private,-,本地\n")
        updated = next(flow.rows(self.root,config))
        self.assertEqual(updated["baseline"],row["baseline"])
        self.assertEqual(updated["next"],"已关联，待核证据")

    def test_agent_interrupted_run_is_a_hint_not_a_trial(self):
        import os
        from unittest.mock import patch
        self.bind()
        folder = self.root / "runs"
        run = folder / "R01-sample"
        run.mkdir(parents=True)
        (run/"result.log").write_text("private content")
        (folder/"R01-link").symlink_to(run)
        (folder/"R02-other").mkdir()
        with patch.object(flow, "HOME", self.root/"local"), patch.dict(os.environ, CODEX_THREAD_ID="sample"):
            source = flow.HOME/"agent-evidence"/(flow.data_key(self.root)+".json")
            source.parent.mkdir(parents=True)
            flow.save(source, {"directory": str(folder), "since":0})
            self.assertEqual(maintenance.evidence_candidates(flow,self.root,["R01"]),{})
            config = flow.read(self.root/flow.CONFIG)
            flow.save(self.root/flow.CONFIG,dict(config,framework="Agent Foundry"))
            check = lambda: maintenance.turn_check(flow,self.root,True)
            first = check()
            self.assertIn("R01-sample",str(first))
            self.assertNotIn("private content",str(first))
            self.assertNotIn("R01-link",str(first))
            self.assertEqual(check(),"unchanged")
            shutil.copytree(self.check.parent,self.check.parent.with_name("R02"))
            self.index.write_text(self.index.read_text()+self.index.read_text().replace("R01","R02"))
            flow.save(self.root/".delivery/state/threads.json",[
                {"archived":False,"tasks":["R01","R02","R03"]}])
            before = self.check.read_bytes()
            brief = maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
            self.assertIn("R01-sample",str(brief))
            self.assertIn("合法反例",brief["agentReview"])
            self.assertEqual(brief["同会话需求（核对范围后复用，不继承授权）"],["R02"])
            self.assertEqual(brief["trials"],[])
            self.assertEqual(before,self.check.read_bytes())
            self.check.write_text(self.check.read_text()+"\n见 R01-sample/result.log\n")
            self.assertNotIn("R01-sample",str(check()))
            (run/"new.log").write_text("next")
            os.utime(run/"new.log",(self.check.stat().st_mtime+2,)*2)
            self.assertIn("R01-sample",str(check()))
            folder.rename(self.root/"moved")
            self.assertIn("未核实",str(check()))

    def test_agent_display_extensions_are_opt_in(self):
        self.bind()
        config = flow.read(self.root/flow.CONFIG)
        flow.save(self.root/flow.CONFIG, dict(config, framework="Agent Foundry"))
        folder = self.root / "docs/agent-quality"
        folder.mkdir(parents=True)
        path = folder / "behaviors.csv"
        path.write_text("行为,规则,目标,禁止,变体,相邻,线索,已核断言,验证方式,私有,核对条件,版本\n"
                        "A,B,C,D,E,F,G,test,本地,hidden,跨期,v1\n")
        def view():
            return maintenance.editor_view(flow,self.root)["agent"]
        self.assertEqual(view()["extraLabels"],["核对条件","验证方式"])
        self.assertEqual(view()["beh"][0][11:],["跨期","本地"])
        self.assertNotIn("hidden",str(view()))
        index = self.root/".delivery/reference/agent.json"
        index.parent.mkdir(exist_ok=True)
        flow.save(index,{"displayColumns":["版本","版本","不存在"]})
        self.assertEqual(view()["beh"][0][11:],["跨期","本地","v1"])
        self.assertNotIn("hidden",str(view()))

    def test_agent_receipt_survives_redirection_and_truncation(self):
        self.bind()
        config = flow.read(self.root/flow.CONFIG)
        flow.save(self.root/flow.CONFIG, dict(config, framework="Agent Foundry"))
        folder = self.root/"agent"/"test"
        folder.mkdir(parents=True)
        for name in ("flow.py","maintenance.py","VERSION","board.html"):
            shutil.copy(Path(flow.__file__).with_name(name),folder/name)
        def apply(**fields):
            fields["revision"]=maintenance.managed_revision(flow,self.root)
            with (self.root/"receipt.json").open("wb") as output:
                result=subprocess.run([sys.executable,"-IB",folder/"flow.py","update","R01","--apply"],
                    input=json.dumps(fields).encode(),stdout=output,stderr=subprocess.PIPE,cwd=self.root,check=True)
            return (self.root/"receipt.json").read_bytes(),result.stderr.decode()
        phases=[["核实","进行中","有回执"],["现场","阻塞","缺授权"]]
        data,notice=apply(phases=phases)
        self.assertIn("请负责人决定",notice)
        self.assertIn("请负责人决定".encode(),data[:420])
        self.assertIn("considerTradeoff",json.loads(data))
        self.assertEqual(apply(next="核对本地回执")[1],"")
        self.assertEqual(apply(phases=phases)[1],"")
        phases[0][1]="已完成"
        self.assertIn("请负责人决定",apply(phases=phases)[1])

    def test_agent_remaining_work_does_not_imply_decision(self):
        task = dict(state="进行中", steps=[], phases=[["验真","阻塞","未授权"]])
        finish = {"gaps":[]}
        self.assertIsNone(maintenance.closeout(task,finish))
        note = maintenance.closeout(task,finish,agent=True)
        for term in ("本地可补","负责人","评审","验收","发布"):
            self.assertIn(term,note)
        task["tradeoff"] = dict(status="继续验证",scope="原范围")
        note = maintenance.closeout(task,finish,agent=True)
        self.assertIn("不重复询问",note)
        self.assertNotIn("请其决定",note)
        task["phases"] = []
        self.assertIsNone(maintenance.closeout(task,finish,agent=True))

    def test_personal_bind_relocation_and_stale_board(self):
        self.bind()
        page = self.root/flow.BOARD
        flow.publish([self.root], page)
        self.assertIn('delivery-board-v09', page.read_text())
        other = self.root/'copy'
        shutil.copytree(self.root/'.delivery', other/'.delivery')
        subprocess.run(['git','init','-q'],cwd=other,check=True)
        self.assertEqual(flow.project_key(self.root),flow.project_key(other))
        self.assertNotEqual(flow.data_key(self.root),flow.data_key(other))
        self.assertEqual(flow.scan(other)['alerts'], [])
        self.assertEqual(flow.git(other,'status','--porcelain'), '')
        self.check.write_text(self.check.read_text().replace('本机','新要求'))
        with self.assertRaises(ValueError):
            flow.verify([self.root],page)

    def test_refuse_tracked_personal_and_unsafe_source(self):
        self.bind()
        with self.assertRaises(ValueError):
            flow.local(self.root,'.delivery/state/local.json')
        subprocess.run(['git','add','-f',flow.CONFIG],cwd=self.root,check=True)
        with self.assertRaises(ValueError):
            flow.scan(self.root)

    def test_evidence_tamper_and_escape(self):
        ev = self.root/'.delivery/evidence'
        (ev/'files').mkdir(parents=True)
        proof = ev/'files/proof'
        proof.write_text('test')
        flow.save(ev/'manifest.json',{'files/proof': flow.digest(b'test')})
        flow.save(ev/'index.json',{'item':'files/proof'})
        self.assertEqual(model(self.root)['files'],1)
        proof.write_text('changed')
        with self.assertRaises(ValueError):
            model(self.root)
        proof.unlink()
        proof.symlink_to(self.check)
        with self.assertRaises(ValueError):
            model(self.root)
        flow.save(ev/'manifest.json',{'files/../../CHECKLIST.md':'bad'})
        with self.assertRaises(ValueError):
            model(self.root)

    def edit(self, op, rid="R01", **fields):
        request = dict(op=op, id=rid, revision=maintenance.managed_revision(flow, self.root), **fields)
        with flow.lock(flow.state(self.root)):
            return maintenance.edit_requirement(flow, self.root, request)

    def test_decided_alternatives_exit_the_current_reading_only(self):
        spec=("### 决策 D1 · 哪天？\n建议：原建议\n影响：代价\n负责人决定：今天\n推荐决定：明天"
              "\n### 建议对照 D1 · 原讨论\n备选建议：后天\n变更理由：时间\n取舍：慢"
              "\n### 决策 D2 · 是否继续？\n建议：先试\n影响：待验证"
              "\n### 建议对照 D2 · 调研\n备选建议：暂停\n变更理由：风险\n取舍：延迟")
        visible=maintenance.reading_spec(spec)
        self.assertIn("今天",visible)
        self.assertIn("备选建议：暂停",visible)
        self.assertNotIn("后天",visible)
        self.assertNotIn("明天",visible)
        self.assertIn("后天",maintenance.decision_items(spec)[0]["alternatives"][0]["proposal"])

    def test_discussion_projection_and_recommendations(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待确认"))
        self.edit("update",supplement="## 待核对\n确认部署时间\n\n### 决策 D1 · 使用哪种方案？\n建议：旧方案\n影响：维护成本\n推荐决定：旧选项\n其他选择：自建 ｜ 增加成本\n\n后续核对兼容性")
        self.edit("note",key="D1",answer="保留兼容")
        suggestion=dict(key="D1",proposal="复用现有入口",reason="实测已具备能力",tradeoff="需核对兼容")
        self.edit("update",recommendations=[suggestion])
        task=maintenance.editor_view(flow,self.root)["tasks"][0]
        self.assertIn("旧选项",task["timeline"][-1]["spec"])
        self.assertNotIn("旧选项",task["spec"])
        self.assertIn("后续核对兼容性",task["pendingNote"])
        self.assertNotIn("推荐决定",task["pendingNote"])
        self.assertEqual(task["decisions"][0]["note"],"保留兼容")
        self.assertEqual(task["decisions"][0]["options"][0]["text"],suggestion["proposal"])
        self.edit("decide",key="D1",answer="另定方案")
        with self.assertRaises(ValueError):
            self.edit("update",recommendations=[suggestion])
        brief=maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.assertNotIn("实测已具备能力",str(brief))
        self.assertNotIn("D1",brief["pendingNote"])
        self.assertEqual(brief["decisions"][0]["answer"],"另定方案")
        self.assertNotIn("decision.review",[x["code"] for x in maintenance.editor_view(flow,self.root)["tasks"][0]["lint"]])

    def test_research_never_counts_as_formal_acceptance(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待确认"))
        self.edit("update",supplement="### 决策 D1 · 首期？\n建议：试用\n影响：成本")
        self.edit("decide",key="D1",answer="试用")
        rows=[["体验","部分通过","发现问题","旧报告"],["正式","未验证","待验证",""]]
        self.check.write_text("实机验收："+json.dumps(rows,ensure_ascii=False)+"\n"+self.check.read_text())
        get=lambda: maintenance.requirements(self.root/".delivery")["R01"]
        self.assertNotIn("decisionKey",get()["review"])
        with self.assertRaises(ValueError):
            self.edit("update",research={"无此行":"核查"})
        self.edit("update",research={"体验":"旧版调研"})
        self.assertIn("decisionKey",get()["review"])
        result=maintenance.trial_finish(flow,self.root/".delivery",get())
        self.assertEqual([x["number"] for x in result["gaps"]],[2])
        self.assertFalse(result["ready"])
        self.assertFalse(maintenance.formal_ready(rows[:1],["已留现场截图"],get()["research"]))
        self.assertFalse(maintenance.formal_ready(rows,["已留现场截图"]*2,get()["research"]))
        rows[1][1]="通过"
        self.assertTrue(maintenance.formal_ready(rows,["已留现场截图"]*2,get()["research"]))
        self.assertFalse(maintenance.formal_ready(rows,["已留现场截图","缺图"],get()["research"]))
        self.edit("update",phases=[["开发","进行中","已开始"]])
        with self.assertRaises(ValueError):
            self.edit("update",research={"正式":"不得改变用途"})

    def test_guarded_resume_before_link(self):
        import os, uuid
        self.bind()
        self.check.write_text(self.check.read_text().replace('待复验','待确认'))
        self.edit("update",supplement="### 决策 D01 · 谁看？\n建议：仅本人\n影响：限制查看")
        self.edit("decide",key="D01",answer="本人")
        key=maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]["review"]["decisionKey"]
        def attempt(k):
            return subprocess.run([sys.executable,"-IB",flow.__file__,"next","--id","R01","--resume","--if-key",k],
                cwd=self.root,env=dict(os.environ,CODEX_THREAD_ID=str(uuid.uuid4())),capture_output=True)
        path=flow.state(self.root)/"threads.json"
        self.assertNotEqual(attempt("0"*16).returncode,0)
        self.assertFalse(path.exists())
        self.assertEqual(attempt(key).returncode,0)
        orig=path.read_bytes()
        self.edit("update",next="核对",decisionReview=dict(key=key,summary="不用调整"))
        self.assertNotEqual(attempt(key).returncode,0)
        self.assertEqual(path.read_bytes(),orig)

    def test_decision_review_receipt_and_accumulated_delta(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace('待复验','待确认'))
        self.edit("update",supplement="### 决策 D01 · 首期开放？\n建议：仅本人\n影响：限制查看")
        def current():
            return maintenance.editor_view(flow,self.root)["tasks"][0]
        self.assertNotIn("decisionKey",current()["review"])
        self.edit("decide",key="D01",answer="仅本人")
        original=self.check.read_text()
        for status,source,allowed in [("未验证","",True),("未验证","已有现场图",False),("失败","失败记录",False)]:
            plan=json.dumps([["现场",status,"开发后核对",source]],ensure_ascii=False)
            self.check.write_text("实机验收："+plan+"\n"+original)
            self.assertEqual("decisionKey" in current()["review"],allowed)
        self.check.write_text(original)
        key=current()["review"]["decisionKey"]
        receipt=dict(key=key,summary="已有实机项覆盖本人查看")
        self.edit("update", next="等待授权", decisionReview=receipt)
        self.assertEqual(current()["review"]["decisionReview"],receipt["summary"])
        self.assertEqual(current()["checkDelta"],[])
        full=maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]["review"]
        self.assertIn("当时",full["receiptScope"])
        self.assertEqual(full["decisionReview"],receipt["summary"])
        self.edit("update",next="下一步",groups=[dict(index=0,steps=[[True,"验证","样本"]])])
        self.assertEqual(current()["review"]["decisionReview"],receipt["summary"])
        saved=self.check.read_text()
        self.check.write_text(saved.replace("## 验收项\n","## 验收项\n- [ ] 新验收标准\n"))
        self.assertIn("previousReview",current()["review"])
        self.assertIn("decision.review",[x["code"] for x in current()["lint"]])
        self.check.write_text(self.check.read_text().replace("待确认","进行中"))
        self.assertIn("previousReview",current()["review"])
        self.assertNotIn("decision.review",[x["code"] for x in current()["lint"]])
        self.check.write_text(saved)
        with self.assertRaises(ValueError):
            self.edit("update",next="旧版本",decisionReview=receipt)
        self.edit("reopen",key="D01")
        self.assertNotIn("decisionKey",current()["review"])
        self.edit("decide",key="D01",answer="仅本人")
        self.assertNotIn("decisionReview",current()["review"])
        for i in range(2):
            receipt["key"]=current()["review"]["decisionKey"]
            self.edit("update",next="等待授权",groups=[dict(index=i,steps=[[False,"本人查看",""]])],
                      **({"decisionReview":receipt} if i else {}))
        result=current()
        self.assertEqual([x["after"][0][0] for x in result["checkDelta"]],["子项 1.1","子项 2.1"])
        self.assertEqual(result["review"]["decisionReview"],receipt["summary"])
        self.assertEqual(result["done"],1)

    def test_templates_and_lint_are_incremental(self):
        self.bind()
        self.assertNotIn("fictionalExample",maintenance.template(flow,["phase"]))
        for name,fields in maintenance.CARD_FIELDS.items():
            for kind in maintenance.EXAMPLES:
                self.assertEqual(len(fields)+2,len(maintenance.template(flow,[name,kind])["fictionalExample"]))
        with self.assertRaises(ValueError):
            maintenance.template(flow,["phase","other"])
        self.assertTrue(maintenance.lint(flow,self.root,"R01")["counts"]["warning"])
        old=self.check.read_text().partition("## 验收项")[2]
        card=["acceptance",1,"实机查看","查询","逐格对照"]
        self.edit("update",cards=[card])
        self.assertEqual(old,self.check.read_text().partition("## 验收项")[2])
        self.assertEqual({"acceptance1":card[2:]},model(self.root)["tasks"][0]["cards"])
        self.assertTrue(self.edit("update",cards=[card])["unchanged"])
        for bad in ([card,card], [card[:-1]], [["phase",0,*card[2:]]], [card[:2]+["a\nb",*card[3:]]]):
            with self.assertRaises(ValueError):
                self.edit("update",cards=bad)

    def test_changed_phase_invalidates_previous_explanation(self):
        self.bind()
        self.edit("update",phases=[["比对","进行中","样本"]],cards=[["phase",0,"目标","部分完成","一致","样本"]])
        self.edit("update",phases=[["比对","已完成","记录"]])
        self.assertFalse(model(self.root)["tasks"][0]["cards"])

    def test_lint_verifies_attachments(self):
        self.bind()
        docs=self.index.parent
        ev=docs/"evidence"
        (ev/"files").mkdir(parents=True,exist_ok=True)
        proof=ev/"files/proof"
        proof.write_text("sample")
        flow.save(ev/"manifest.json",{"files/proof":flow.digest(b"sample")})
        flow.save(docs/"state/links.json",{"R01":{"截图之外的证据":"files/proof"}})
        self.assertEqual(0,maintenance.lint(flow,self.root,"R01")["counts"]["error"])
        proof.write_text("modified")
        self.assertEqual(1,maintenance.lint(flow,self.root,"R01")["counts"]["error"])

    def test_unresolved_note_is_separate_from_numbered_decisions(self):
        self.bind()
        path=self.check.with_name("SPEC.md")
        path.write_text(path.read_text()+"\n## 待核对\n仍有问题甲与乙\n## 其他\n无关资料")
        view=maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(view["pending"],0)
        self.assertEqual(view["pendingNote"],"仍有问题甲与乙")
        self.assertEqual(view["decisions"],[])

    def test_template_limit_can_quote_retired_standard(self):
        self.bind()
        data=dict(basis="取消本机",spec="# 示例\n已确认范围：实机\n明确排除：本机",
                  items=[dict(title="实机",steps=[])],retire=[],excludeTexts=["本机"])
        self.edit("update",reframe=data,scopeReview="不再要求本机")
        self.edit("update",phases=[["核对","进行中","样本"]],cards=[["phase",0,"目标","结果","条件","本机"]],scopeReview="限制说明")
        self.assertEqual(0,maintenance.lint(flow,self.root,"R01")["counts"]["error"])
        with self.assertRaisesRegex(ValueError,"退出范围"):
            self.edit("add",text="本机",scopeReview="不能恢复")

    def test_card_targets_survive_reordering_only(self):
        self.bind()
        self.edit("update",cards=[["acceptance",0,"原场景","操作","预期"]])
        self.check.write_text(self.check.read_text().replace("- [x] 本机\n- [ ] 实机","- [ ] 实机\n- [x] 本机"))
        self.assertIn("acceptance1",model(self.root)["tasks"][0]["cards"])
        self.check.write_text(self.check.read_text().replace("- [x] 本机","- [x] 新标准"))
        report=maintenance.lint(flow,self.root,"R01")
        self.assertEqual(report["issues"]["R01"][0]["code"],"template.orphan")
        self.assertFalse(model(self.root)["tasks"][0]["cards"])
        self.assertIn("orphanCards",maintenance.resume_view(flow,self.root,"R01")["active"]["R01"])
        self.edit("create",title="另一个",state="待开发",next="核对",spec="范围",check="标准")
        self.edit("update","R02",next="继续核查")
        self.edit("update",cards=[["acceptance",1,"新场景","操作","预期"]])
        self.assertEqual(maintenance.lint(flow,self.root,"R01")["counts"]["error"],0)
        self.assertIn("原场景", (self.index.parent/"state/evolution.json").read_text())

    def test_activation_rejects_unrelated_entry(self):
        from unittest.mock import patch
        self.bind()
        page = self.root / flow.BOARD
        flow.atomic(page, "keep")
        with patch.object(maintenance, "systemctl") as ctl:
            with self.assertRaisesRegex(ValueError, "保留非工作台"):
                maintenance.activation(flow, self.root, "enable")
            ctl.assert_not_called()
        self.assertEqual(page.read_text(), "keep")

    def test_restore_original_archive_date(self):
        from unittest.mock import patch
        self.bind()
        with patch.object(flow, "now", return_value="2026-10-01"):
            self.edit("archive", reason="延期")
        with patch.object(flow, "now", return_value="2026-10-02"):
            self.edit("delete")
        self.assertEqual(model(self.root)["tasks"][0]["at"], "2026-10-02")
        self.edit("restore")
        self.assertEqual(model(self.root)["tasks"][0]["at"], "2026-10-01")

    def test_upgrade_legacy_archive_and_removed_checks(self):
        self.bind()
        before = self.index.read_bytes()
        metadata = dict(bin="archive", reason="旧版收起", removed=[[1, [False, "旧条件"]]])
        self.check.write_text(self.check.read_text().replace(
            "## 验收项", "管理记录：" + json.dumps(metadata,ensure_ascii=False) + "\n## 验收项"))
        with flow.lock(flow.state(self.root)):
            maintenance.upgrade_index(flow,self.root)
            maintenance.upgrade_index(flow,self.root)
        self.assertNotIn("示例", self.index.read_text())
        self.assertNotIn("旧条件", self.check.read_text())
        self.assertFalse(maintenance.next_turn(flow,self.root)["active"])
        self.edit("restore")
        self.assertEqual(before,self.index.read_bytes())
        self.assertNotIn("旧条件", str(maintenance.next_turn(flow,self.root,"R01")))
        self.edit("recover",index=0)
        self.assertEqual(model(self.root)["tasks"][0]["checks"][1], [False,"旧条件"])

    def test_long_turn_fields_keep_distinguishing_suffix(self):
        self.bind()
        prefix = "范围" * 202
        previous = None
        for suffix in ("当日核对", "次日只读"):
            self.edit("edit", title=prefix + suffix, state="进行中", next=prefix + suffix)
            summary = maintenance.next_turn(flow, self.root)
            self.assertNotEqual(previous, summary["fingerprint"])
            previous = summary["fingerprint"]
            for view in (summary, maintenance.next_turn(flow, self.root, "R01")):
                for key in ("title", "next"):
                    self.assertEqual(view["active"]["R01"][key], prefix + suffix)

    def test_per_thread_check_and_manual_refresh(self):
        from unittest.mock import patch
        self.bind()
        def check(thread, brief=True):
            with patch.dict("os.environ", CODEX_THREAD_ID=thread):
                return maintenance.turn_check(flow,self.root,brief)
        for thread in ("sample-one","sample-two"):
            self.assertEqual(check(thread)["mode"], "initial")
            self.assertEqual(check(thread), "unchanged")
        self.check.write_text(self.check.read_text().replace("实机","现场"))
        self.assertEqual(check("sample-one")["updated"], {"R01":["checks"]})
        self.assertEqual(check("sample-one"),"unchanged")
        manual = check("sample-two",False)
        self.assertEqual(manual["updated"],{"R01":["checks"]})
        self.assertIn("R01",manual["active"])
        self.assertIn("R01",check("sample-two",False)["active"])
        self.edit("archive",reason="延期")
        self.assertEqual(check("sample-one")["exited"],["R01"])
        self.assertEqual(check("sample-new"),{"mode":"initial","active":{}})
        self.assertEqual(check("sample-two")["exited"],["R01"])
        self.edit("restore")
        self.assertEqual(check("sample-new")["added"],["R01"])
        files=list((flow.state(self.root)/"turns").glob("*.json"))
        self.assertEqual(len(files),3)
        for p in files:
            self.assertNotIn("sample-",str(p.name)+p.read_text())
            self.assertNotIn("示例",p.read_text())
        self.assertEqual(flow.git(self.root,"status","--porcelain","--",".delivery"),"")

    def test_legacy_review_needs_proven_baseline(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待确认"))
        self.edit("update",supplement="### 决策 D1 · 首期？\n建议：试用\n影响：成本")
        self.edit("decide",key="D1",answer="试用")
        docs=self.root/".delivery"
        review=lambda: maintenance.requirements(docs)["R01"]["review"]
        self.check.write_text('实机验收：[["调研","未验证","核对",""]]\n'+self.check.read_text())
        receipt="决策核对："+review()["decisionKey"]+" 原说明\n"
        self.check.write_text(receipt+self.check.read_text())
        self.edit("update",research={"调研":"现状对照"})
        self.assertEqual(review()["decisionReview"],"原说明")
        self.edit("update", next="准备核查")
        self.assertEqual(review()["decisionReview"],"原说明")
        self.check.write_text(self.check.read_text().replace("本机","新标准"))
        self.assertIn("previousReview",review())
        self.check.write_text(self.check.read_text().replace("新标准","本机"))
        (docs/"state/evolution.json").unlink()
        self.assertIn("previousReview",review())

    def test_research_hint_only_for_unchanged_suggestions(self):
        from unittest.mock import patch
        self.bind()
        rows=[["体验","部分通过","发现问题","旧报告"]]
        self.check.write_text("实机验收："+json.dumps(rows,ensure_ascii=False)+"\n"+
                              self.check.read_text().replace("待复验","待确认"))
        self.edit("update",supplement="### 决策 D1 · 使用哪种方案？\n建议：旧方案\n影响：成本")
        with patch.dict("os.environ", CODEX_THREAD_ID="research"):
            check=lambda: maintenance.turn_check(flow,self.root,True)
            check()
            self.edit("update",research={"体验":"旧版调研"})
            self.assertIn("D1",check()["changed"]["R01"]["hint"])
            self.assertEqual(check(),"unchanged")
            suggestion=dict(key="D1",proposal="新方案",reason="已验证",tradeoff="需维护")
            self.edit("update",research={"体验":"补充依据"},recommendations=[suggestion])
            self.assertNotIn("hint",check()["changed"]["R01"])
            self.edit("update",next="继续核查")
            self.assertNotIn("hint",check()["changed"]["R01"])

    def test_turn_failure_does_not_advance(self):
        from unittest.mock import patch
        self.bind()
        with patch.dict("os.environ",CODEX_THREAD_ID="",CODEX_SESSION_ID=""):
            for _ in range(2):
                self.assertEqual(maintenance.turn_check(flow,self.root,True)["mode"],"no-session")
        with patch.dict("os.environ",CODEX_THREAD_ID="sample"):
            check=lambda: maintenance.turn_check(flow,self.root,True)
            check()
            path=next((flow.state(self.root)/"turns").glob("*.json"))
            before=path.stat().st_mtime_ns
            self.assertEqual(check(),"unchanged")
            self.assertEqual(before,path.stat().st_mtime_ns)
            old=self.check.read_text()
            self.check.write_text("broken")
            with self.assertRaises(ValueError):
                check()
            self.check.write_text(old.replace("核对","再核"))
            self.assertEqual(check()["updated"],{"R01":["info"]})
            path.write_text("{")
            self.assertEqual(check()["mode"],"initial")
            path.unlink()
            path.symlink_to(self.check)
            with self.assertRaises(ValueError):
                check()

    def test_turn_redacted_info_and_middle_restore(self):
        from unittest.mock import patch
        self.bind()
        for title in ("中间项", "末项"):
            self.edit("create", title=title, state="待开发", next="核对", spec="范围", check="标准")
        with patch.dict("os.environ", CODEX_THREAD_ID="order"):
            self.edit("archive","R02",reason="暂缓")
            maintenance.turn_check(flow,self.root,True)
            self.edit("restore","R02")
            delta=maintenance.turn_check(flow,self.root,True)
            self.assertEqual(delta["order"], ["R01","R02","R03"])
            self.assertEqual(delta["added"], ["R02"])
            original=self.check.read_text()
            for n in ("a","b"):
                self.check.write_text(original.replace("核对", "https://example.invalid/" + n))
                delta=maintenance.turn_check(flow,self.root,True)
                self.assertEqual(delta["updated"],{"R01":["info"]})
                self.assertNotIn("example.invalid",str(delta))
                self.assertNotIn("example.invalid",str(maintenance.turn_check(flow,self.root,False)))

    def test_progress_readback_and_explicit_start(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待开发"))
        def apply(**fields):
            fields["revision"] = maintenance.managed_revision(flow, self.root)
            return json.loads(subprocess.check_output(
                [sys.executable, "-IB", flow.__file__, "update", "R01", "--apply"],
                cwd=self.root, text=True, input=json.dumps(fields)))
        before = model(self.root)["tasks"][0]["checks"]
        self.assertNotIn("hint",apply(validation="仅试验")["readback"])
        preview = apply(implementation="已有原型")["readback"]
        self.assertEqual(preview["state"],"待开发")
        self.assertIn("hint",preview)
        result = apply(started=True, implementation="已实现读取", next="核对失败重试")
        self.assertEqual(result["readback"],dict(state="进行中",verified=["implementation","next"]))
        task = model(self.root)["tasks"][0]
        self.assertEqual(task["checks"],before)
        self.assertEqual(task["state"],"进行中")
        self.assertEqual(task["phases"],[])
        repeated = apply(implementation="已实现读取", next="核对失败重试")
        self.assertTrue(repeated["unchanged"])
        self.assertNotIn("readback",repeated)

    def test_start_does_not_bypass_existing_constraints(self):
        self.bind()
        original = self.check.read_text()
        for state in ("待确认","暂停","阻塞","待复验","待验收"):
            self.check.write_text(original.replace("待复验",state))
            with self.assertRaises(ValueError):
                self.edit("update",started=True,implementation="说明")
        self.check.write_text(original.replace("待复验","待开发"))
        for bad in (dict(next="授权"),dict(implementation="试验",research={}),
                    dict(implementation="说明",decisionReview={}),dict(implementation="说明",phases=[])):
            with self.assertRaises(ValueError):
                self.edit("update",started=True,**bad)
        self.edit("update",phases=[["实现","未开始",""]])
        with self.assertRaises(ValueError):
            self.edit("update",started=True,implementation="不能跳过阶段")
        self.edit("update",phases=[["实现","进行中","已实现读取"]],implementation="已实现读取")
        self.assertEqual(model(self.root)["tasks"][0]["state"],"进行中")

    def test_unbound_trial_hint_is_incremental_and_read_only(self):
        from unittest.mock import patch
        self.bind()
        row=["浏览器","未验证","准备",""]
        self.edit("update",trials=[row],cards=[["trial",0,"候选版","打开","展示"]])
        path=self.root/".delivery/state/trial-runs.json"
        entry=dict(run="a"*24,trial=row,environment=row[0],standard="实机",
                   status="已留现场截图",images=["example"])
        with patch.dict("os.environ",CODEX_THREAD_ID="progress-test"), \
                patch.object(maintenance,"screenshot_bytes",side_effect=AssertionError):
            def check():
                return maintenance.turn_check(flow,self.root,True)
            check()
            before=self.check.read_bytes()
            flow.save(path,{"R01":[entry]})
            self.assertEqual(check()["changed"]["R01"]["unboundTrials"],[1])
            self.assertEqual(check(),"unchanged")
            self.assertEqual(self.check.read_bytes(),before)
            with patch.dict("os.environ",CODEX_THREAD_ID="new-session"):
                self.assertEqual(check()["active"]["R01"]["unboundTrials"],[1])
            flow.save(path,{"R01":[entry,dict(entry,run="b"*24,bound=row)]})
            self.assertNotIn("unboundTrials",check()["changed"]["R01"])
            self.assertEqual(check(),"unchanged")

    def test_lint_does_not_turn_saved_edit_into_failure(self):
        self.bind()
        def cli(*args,body=None):
            return json.loads(subprocess.check_output([sys.executable,"-IB",flow.__file__,"update","R01",*args],
                cwd=self.root,input=json.dumps(body),text=True))
        path=self.index.parent/"state/threads.json"
        for bad,next_step in (("[{}]","检查"),("{","复核")):
            path.write_text(bad)
            result=cli("--apply",body=dict(revision=cli("--brief")["revision"],next=next_step))
            self.assertEqual(next_step,cli("--brief")["next"])
            self.assertEqual("error",result["lint"][0]["level"])
            self.assertIn("threads.json",result["lint"][0]["message"])

    def test_cli_brief_and_order_only_change(self):
        import os
        self.bind()
        self.edit("create",title="另一个",state="待开发",next="核对",spec="范围",check="标准")
        def cli(*args):
            return subprocess.check_output([sys.executable,"-IB",flow.__file__,*args],
                cwd=self.root,env=dict(os.environ,CODEX_THREAD_ID="cli-test"),text=True)
        status = json.loads(cli("status"))
        self.assertIn("R02",status["requirements"])
        self.assertIn("delivery next --id",status["requirementsGuide"])
        self.assertEqual(json.loads(cli("check","--brief"))["mode"],"initial")
        self.assertEqual(cli("check","--brief"),"unchanged\n")
        self.index.write_text("".join(reversed(self.index.read_text().splitlines(True))))
        self.assertEqual(json.loads(cli("check","--brief"))["order"],["R02","R01"])
        self.assertEqual(list(json.loads(cli("/check"))["active"]),["R02","R01"])
        self.assertIn("delivery check --brief",(self.root/"AGENTS.md").read_text())

    def test_reference_access_requires_scoped_file_and_spec_link(self):
        docs = self.index.parent
        folder = docs/"reference/R01"
        folder.mkdir(parents=True)
        path = folder/"资料.md"
        path.write_text("项目参考")
        spec = self.check.with_name("SPEC.md")
        spec.write_text(spec.read_text()+"\n[同事资料](../../reference/R01/资料.md)\n[其他](../../reference/R02/资料.md)")
        self.assertEqual(maintenance.reference_text(flow,docs,"R01",0),"项目参考")
        with self.assertRaises(ValueError):
            maintenance.reference_text(flow,docs,"R01",1)
        path.unlink()
        path.symlink_to(self.check)
        with self.assertRaises(ValueError):
            maintenance.reference_text(flow,docs,"R01",0)

    def test_priority_changes_only_index_order(self):
        self.bind()
        for title in ("二","三"):
            self.edit("create",title=title,state="待确认",next="核对",spec="范围",check="验收")
        self.edit("archive",rid="R02",reason="暂停")
        self.index.write_text(self.index.read_text()+"\n[AC01]: requirements/R01/CHECKLIST.md\n")
        old = self.check.read_bytes()
        self.edit("priority",rid="R03",position=0)
        self.assertEqual(list(maintenance.next_turn(flow,self.root)["active"]),["R03","R01"])
        self.assertEqual(old,self.check.read_bytes())
        self.assertTrue(self.index.read_text().endswith("[AC01]: requirements/R01/CHECKLIST.md\n"))
        self.assertTrue(self.edit("priority",rid="R03",position=0)["unchanged"])
        for pos in (True,-1,2):
            with self.assertRaises(ValueError):
                self.edit("priority",position=pos)
        self.edit("restore",rid="R02")
        self.assertEqual(list(maintenance.next_turn(flow,self.root)["active"]),["R03","R02","R01"])

    def test_reframe_requires_complete_mapping_and_protects_retired(self):
        self.bind()
        get = lambda: maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        self.edit("update",groups=[dict(index=1,steps=[[True,"核对来源","原始依据"]])])
        data = dict(basis="用户取消本机验收",spec="# 示例\n\n已确认范围：实机\n明确排除：本机",
                    items=[dict(title="新标准",steps=[])],retire=[],excludeTexts=["本机"])
        with self.assertRaisesRegex(ValueError,"遗漏"):
            self.edit("update",reframe=data,scopeReview="原文")
        data["items"][0]["steps"]=[[1,0]]
        with self.assertRaisesRegex(ValueError,"明确排除"):
            self.edit("update",reframe=data)
        self.edit("update",reframe=data,scopeReview="不再要求本机")
        self.assertEqual(get()["checks"],[[False,"新标准"]])
        self.assertTrue(get()["steps"][0][0][0])
        self.assertNotIn("timeline",get())
        with self.assertRaisesRegex(ValueError,"退出范围"):
            self.edit("add",text="本机",scopeReview="错误复用")
        with self.assertRaisesRegex(ValueError,"明确排除"):
            self.edit("update",groups=[dict(index=0,steps=[[False,"其他",""]])])
        with self.assertRaisesRegex(ValueError,"restoreBasis"):
            self.edit("update",scopeReview="擅自恢复",reframe=dict(data,spec="# 示例\n已确认范围：全部",items=[dict(title="新标准",steps=[[0,0]])]))
        with self.assertRaisesRegex(ValueError,"明确排除"):
            self.edit("update",next="恢复本机")
        with self.assertRaisesRegex(ValueError,"代填"):
            self.edit("update",scopeReview="未授权",reframe=dict(data,spec=data["spec"]+"\n### 决策 D01 · 决定？\n建议：调整\n影响：变化\n负责人决定：同意"))
        with self.assertRaisesRegex(ValueError,"明确排除"):
            self.edit("update",goals=[dict(index=0,goal="本机")])
        with self.assertRaisesRegex(ValueError,"退出范围"):
            self.edit("update",goals=[dict(index=0,goal="本机")],scopeReview="原文回流")
        self.edit("update",goals=[dict(index=0,goal="正常目标")],scopeReview="正常注释")
        for title in ("实机","核对真机","实机"):
            self.edit("update",scopeReview="范围不变",reframe=dict(data,excludeTexts=[],items=[dict(title=title,steps=[[0,0]])]))
        data.update(excludeTexts=[],spec="# 示例\n\n已确认范围：全部",restoreBasis="用户恢复原项",
                    items=[dict(title="本机",steps=[[0,0]])])
        self.edit("update",reframe=data,scopeReview="负责人明确恢复")
        self.assertEqual(get()["checks"],[[False,"本机"]])

    def test_reorder_and_display_goal_preserve_existing_acceptance(self):
        self.bind()
        self.edit("update",groups=[dict(index=0,steps=[[True,"准备","甲"],[True,"复核","乙"]])])
        data = dict(spec="# 示例\n已确认范围：本机和实机",basis="重排",
                    items=[dict(title="本机"+maintenance.GOAL+"可试用",steps=[[0,1],[0,0]]),
                           dict(title="实机",steps=[]),dict(title="异步",steps=[])],retire=[])
        self.edit("update",reframe=data)
        self.assertTrue(model(self.root)["tasks"][0]["checks"][0][0])
        data["items"][0]["title"]="增加实际新要求"
        self.edit("update",reframe=data)
        self.assertFalse(model(self.root)["tasks"][0]["checks"][0][0])

    def test_late_scope_lock_is_persisted_once(self):
        self.bind()
        self.edit("remove",index=0)
        data = dict(spec="# 示例\n已确认范围：实机\n明确排除：本机",
                    items=[dict(title="实机",steps=[])],retire=[],basis="负责人取消本机验收")
        self.edit("update",reframe=data,scopeReview="已移除")
        data.update(excludeRemoved=[0])
        result = self.edit("update",reframe=data,scopeReview="锁定已移除原件")
        self.assertFalse(result.get("unchanged"))
        self.assertTrue(self.edit("update",reframe=data,scopeReview="再次核对")["unchanged"])
        with self.assertRaisesRegex(ValueError,"退出范围"):
            self.edit("recover",index=0,scopeReview="尝试恢复")

    def test_capture_checks_scope_integrity_and_never_accepts(self):
        self.bind()
        before = self.check.read_bytes()
        helper = maintenance.capture(flow,self.root,"R01")
        self.assertEqual(helper["items"],["本机","实机"])
        fields = dict(standard="实机",action="读取",environment="隔离",failed=True,
                      png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        docs=self.root/".delivery"
        result=maintenance.capture(flow,self.root,"R01",fields)
        self.assertEqual(before,self.check.read_bytes())
        self.assertTrue(maintenance.stored(docs,"screens.json")["R01"][0]["failed"])
        current=maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        self.assertNotIn("screens",current)
        self.assertEqual(current["businessScreens"],[0,1])
        with self.assertRaises(ValueError):
            maintenance.capture(flow,self.root,"R01",dict(fields,png="AAAA"))
        with self.assertRaises(ValueError):
            maintenance.capture(flow,self.root,"R01",dict(fields,action="password=sample"))
        self.edit("replace",index=1,text="不同的标准")
        with self.assertRaisesRegex(ValueError,"标准已变更"):
            maintenance.capture(flow,self.root,"R01",fields)
        key=result["key"]
        self.assertTrue(maintenance.screenshot_bytes(flow,docs,"R01",key))
        (docs/"evidence/screens/R01"/(key+".png")).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError,"摘要变化"):
            maintenance.screenshot_bytes(flow,docs,"R01",key)

    def test_decision_reply_only_matches_submitted_answer(self):
        question="直接交付还是补测？"
        answer="补测后再确认"
        body=json.dumps([dict(questionItemId="q",question=question,answer=answer)])
        text="<send_user_message_question_reply>\n"+body+"\n</send_user_message_question_reply>"
        self.assertTrue(maintenance.decision_matches(text,answer))
        for wrong in (question,text,"补测","直接交付"):
            self.assertFalse(maintenance.decision_matches(text,wrong))
        self.assertFalse(maintenance.decision_matches(text.replace(body,"{"),answer))

    def test_independent_without_orphan_credit(self):
        self.bind()
        rows=[[name,"未验证","准备",""] for name in ("[非页面] 核对 · 实机","其他专项")]
        self.edit("update",trials=rows,cards=[["trial",i,"版本","操作","符合"] for i in range(2)])
        report=self.root/"report.txt"
        report.write_text("核对相符")
        receipt=maintenance.run_trial(flow,self.root,["R01","2","1","file",report.name])["receipt"]
        rows[0][1:]=["通过","符合",receipt]
        self.edit("update",trials=rows,cards=[["trial",i,"版本","操作","符合"] for i in range(2)])
        def finish():
            return model(self.root)["tasks"][0]["finish"]
        self.assertFalse(finish()["ready"])
        self.assertEqual(finish()["attention"]["待关联"],[2])
        self.assertEqual(finish()["reviewableItems"],[2])
        with self.assertRaises(ValueError):
            self.web("accept",index=0)
        self.edit("update",results=[[2,"专项场景","反例","部分验证","只测一部分",1]])
        self.assertNotIn("reviewableItems",finish())
        self.assertEqual(finish()["attention"]["分项待核"],[1])
        self.edit("update",results=[[2,"专项场景","反例","已验证","原报告含完整断言",1,receipt]])
        self.web("accept",index=1)
        self.assertTrue(model(self.root)["tasks"][0]["checks"][1][0])
        with self.assertRaises(ValueError):
            self.web("signoff",target="已完成",conclusion="不可签收")

    def test_external_scope_keeps_mixed_failure(self):
        from unittest.mock import patch
        self.bind()
        rows=[["现场 · 实机","未验证","准备",""],["外部 · 本机","未验证","未部署",""]]
        self.edit("update",trials=rows,cards=[["trial",i,"版本","操作","结果"] for i in range(2)])
        self.edit("update",results=[[2,"核心业务","甲","缺数据","无现场样本",1],
                                    [1,"专项场景","乙","缺环境","未部署",2],
                                    [2,"核心业务","丙","未达标","实际失败",1]])
        scope=dict(external=[["甲","无法构造"],["乙","外部部署"]],excluded=[[2,"无候选版"]],quote="本次移出")
        with self.assertRaises(ValueError):
            self.edit("update",trialScope=scope)
        with patch.object(maintenance,"decision_source",side_effect=lambda *a, **kw: a[4] if kw.get("feedback") else "2026-01-01"):
            with self.assertRaises(ValueError):
                self.edit("update",trialScope=dict(scope,external=[["丙","不可改写"]]))
            with self.assertRaises(ValueError):
                self.edit("update",results=[[2,"核心业务","丙","缺环境","无部署",1]])
            with self.assertRaises(ValueError):
                self.edit("update",trialScope=dict(scope,excluded=[[1,"混合组"]]))
            self.edit("update",trialScope=scope)
        task=model(self.root)["tasks"][0]
        self.assertEqual([x["title"] for x in task["externalChecks"]],["甲","乙"])
        self.assertEqual([x["state"] for x in task["results"]],["未达标"])
        self.assertEqual([x["number"] for x in task["finish"]["gaps"]],[1])
        self.assertFalse(task["finish"]["ready"])

    def test_partial_receipt_reuse_is_scoped(self):
        self.bind()
        rows=[["[非页面] 现场 · 实机","未验证","准备",""]]
        self.edit("update",trials=rows,cards=[["trial",0,"版本","操作","符合"]])
        report=self.root/"report.txt"
        report.write_text("已测甲，缺乙")
        receipt=maintenance.run_trial(flow,self.root,["R01","2","1","file",report.name])["receipt"]
        rows[0][1:]=["部分通过","甲符合",receipt]
        self.edit("update",trials=rows,cards=[["trial",0,"版本","操作","符合"]])
        entry=[2,"核心业务","甲","已验证","只核甲",1]
        with self.assertRaises(ValueError):
            self.edit("update",results=[entry+["[实机 旧回执]"]])
        result=self.edit("update",results=[entry+[receipt],[2,"专项场景","乙","缺数据","缺同版样本",1]])
        self.assertNotIn("considerTradeoff",result)
        task=model(self.root)["tasks"][0]
        self.assertFalse(task["finish"]["ready"])
        self.assertEqual(task["finish"]["attention"]["缺数据"],[1])
        self.assertEqual(task["results"][0]["state"],"已验证")
        self.web("update",resultAck=0)
        self.assertFalse(model(self.root)["tasks"][0]["checks"][1][0])
        report.write_text("替换")
        self.assertEqual(model(self.root)["tasks"][0]["results"][0]["state"],"待复核")
        with self.assertRaises(ValueError):
            self.web("update",resultAck=0)

    def test_layered_needs_keep_each_standard(self):
        data=dict(spec="范围",needs=[dict(title="打开",problem="慢",goal="快",checks=[
            ["打开","点开","可见"],["计数","检查","一次","技术验证"],["高峰","并发","可用","专项场景"]])])
        compiled=maintenance.expand_needs(flow,data)
        needs=maintenance.business_needs(compiled["spec"],[[False,x] for x in compiled["checks"]],[])
        self.assertEqual(needs["items"][0]["layers"],{"核心业务":[0],"技术验证":[1],"专项场景":[2]})
        data["needs"][0]["checks"][1][-1]="其它"
        with self.assertRaises(ValueError):
            maintenance.expand_needs(flow,data)

    def test_independent_review_and_coverage(self):
        self.bind()
        docs=self.root/".delivery"
        self.edit("toggle",index=0,checked=False)
        rows=[[n,"未验证","待执行",""] for n in ("[非页面] 计划 · 实机","[非页面] 实测 · 实机","[非页面] 另一项 · 本机")]
        cards=[["trial",i,"甲版","核算","金额一致"] for i in range(3)]
        self.edit("update",trials=rows,cards=cards,phases=[["阶段","进行中","已开工"]])
        def finish():
            return maintenance.trial_finish(flow,docs,maintenance.requirements(docs)["R01"])
        report=self.root/"proof.txt"
        report.write_text("金额相符")
        receipt=maintenance.run_trial(flow,self.root,["R01","2","2","file",report.name])
        rows[1][1:]=["通过","金额一致",receipt["receipt"]]
        self.edit("update",trials=rows,cards=cards)
        self.assertEqual(finish()["reuse"],{"1":[2]})
        def cover(i,remaining):
            return self.edit("update",trialScope=dict(coverage=[[i,[2],"已核金额",remaining]]))
        with self.assertRaises(ValueError):
            cover(3,"")
        cover(1,"还需核对税额")
        self.assertEqual(finish()["gaps"][0]["remaining"],"还需核对税额")
        with self.assertRaises(ValueError):
            self.web("accept",index=1)
        cover(1,"")
        self.assertEqual(finish()["reviewableItems"],[2])
        self.assertEqual(len(finish()["proofs"]),1)
        self.assertFalse(finish()["ready"])
        for op,kwargs in [("accept",dict(index=0)),("toggle",dict(index=0,checked=True)),
                          ("signoff",dict(target="已完成",conclusion="不应生效"))]:
            with self.assertRaises(ValueError):
                self.web(op,**kwargs)
        with self.assertRaises(ValueError):
            self.edit("accept",index=1)
        self.web("accept",index=1)
        self.assertEqual([x[0] for x in maintenance.requirements(docs)["R01"]["checks"]],[False,True])
        self.web("feedback",index=1,message="核对口径")
        report.write_text("替换")
        self.assertFalse(finish().get("reviewableItems"))
        self.assertEqual(len(finish()["gaps"]),3)
        with self.assertRaises(ValueError):
            self.web("accept",index=1)

    def test_file_cannot_replace_browser_or_lower_scope(self):
        self.bind()
        rows=[[n,"未验证","待执行",""] for n in ("浏览器 · 实机","[非页面] 日志 · 实机")]
        cards=[["trial",i,"构建一","打开","身份正确"] for i in range(2)]
        self.edit("update",trials=rows,cards=cards,phases=[["阶段","已完成","开发完成"]])
        report=self.root/"proof.txt"
        report.write_text("已核身份")
        receipt=maintenance.run_trial(flow,self.root,["R01","2","2","file",report.name])
        rows[1][1:]=["通过","身份相符",receipt["receipt"]]
        self.edit("update",trials=rows,cards=cards)
        with self.assertRaisesRegex(ValueError,"不能替代页面"):
            self.edit("update",trialScope=dict(coverage=[[1,[2],"身份正确",""]]))
        self.edit("update",trialScope=dict(coverage=[[1,[2],"身份正确","还需打开页面"]]))
        task=maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(task["trialCoverage"][rows[0][0]]["remaining"],"还需打开页面")
        self.assertEqual(task["state"],"待复验")
        self.edit("update",supplement="改变目标")
        self.assertNotIn("trialCoverage",maintenance.requirements(self.root/".delivery")["R01"])

    def test_scope_fixes_are_proof_bound_and_keep_history(self):
        self.bind()
        docs=self.root/".delivery"
        names=["[非页面] 导出 · "+x for x in ("原版","不同验收项","复验")]
        rows=[[name,"未验证","待执行",""] for name in names]
        cards=[["trial",i,"版本"+str(i),"导出","金额一致"] for i in range(3)]
        self.edit("update",trials=rows,cards=cards,phases=[["开发","已完成","已核"]])
        get=lambda:maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        finish=lambda:maintenance.trial_finish(flow,docs,maintenance.requirements(docs)["R01"])
        for i,item in enumerate(("2","1","2")):
            path=self.root/str(i)
            path.write_text("结果"+str(i))
            receipt=maintenance.run_trial(flow,self.root,["R01",item,str(i+1),"file",path.name])
            rows[i]=[names[i],"失败" if not i else "通过","金额核对",receipt["receipt"]]
            if i<2:
                self.edit("update",trials=rows,cards=cards)
        with self.assertRaisesRegex(ValueError,"后续通过"):
            self.edit("update",trialScope=dict(fixed=[[1,2,"无关"]]))
        scope=dict(fixed=[[1,3,"复验同一金额差异"]])
        self.edit("update",trials=rows,cards=cards,trialScope=scope)
        self.assertTrue(finish()["ready"])
        self.assertEqual(len(finish()["proofs"]),2)
        self.assertEqual(get()["state"],"待验收")
        self.assertEqual(get()["trials"],rows)
        self.assertEqual(get()["trialHistory"][names[0]]["target"],names[2])
        self.assertTrue(self.edit("update",trialScope=scope)["unchanged"])
        self.assertNotIn("signoff",get())
        path.write_text("已改")
        self.assertEqual([g["number"] for g in finish()["gaps"]],[1,3])
        self.assertFalse(get().get("trialHistory"))
        path.write_text("结果2")
        self.assertTrue(finish()["ready"])
        maintenance.run_trial(flow,self.root,["R01","2","3","file",path.name])
        self.assertFalse(finish()["ready"])
        self.assertNotIn("trialHistory",get())

    def test_exclusion_requires_owner_and_preserves_unrelated_gaps(self):
        from unittest.mock import patch
        self.bind()
        rows=[["甲","失败","金额异常","缺图：中断"],["乙","未验证","保留",""]]
        cards=[["trial",i,"构建甲","查询","金额准确"] for i in range(2)]
        self.edit("update",trials=rows,cards=cards,phases=[["开发","已完成","已核"]])
        docs=self.root/".delivery"
        finish=lambda:maintenance.trial_finish(flow,docs,maintenance.requirements(docs)["R01"])
        data=dict(excluded=[[1,"本期排除甲"]],quote="甲不计本次")
        with self.assertRaises(ValueError):
            self.edit("update",trialScope=data)
        with patch.object(maintenance,"decision_source",side_effect=lambda *a, **kw: a[4] if kw.get("feedback") else "2026-01-01"):
            with self.assertRaisesRegex(ValueError,"全部"):
                self.edit("update",trialScope=dict(data,excluded=data["excluded"]+[[2,"乙"]]))
            with self.assertRaises(ValueError):
                self.web("update",trialScope=data)
            self.edit("update",trialScope=data)
            self.assertTrue(self.edit("update",trialScope=data)["unchanged"])
        self.assertEqual([g["number"] for g in finish()["gaps"]],[2])
        self.assertFalse(finish()["ready"])
        self.assertEqual(finish()["trialHistory"],{"1":"不纳入本次验收"})
        self.edit("update",supplement="验收范围变化")
        self.assertEqual([g["number"] for g in finish()["gaps"]],[1,2])

    def test_scoped_deferral_preserves_evidence_and_signoff(self):
        from unittest.mock import patch
        self.bind()
        row=["[非页面] 验证 · 导出","未验证","等样本",""]
        cards=[["trial",0,"甲版","导出","行数一致"]]
        self.edit("update",trials=[row],cards=cards,phases=[["开发","已完成","实现已核"]])
        report=self.root/"report.txt"
        report.write_text("普通样本已核")
        receipt=maintenance.run_trial(flow,self.root,["R01","2","1","file",report.name])
        row=[row[0],"部分通过","缺大样本",receipt["receipt"]]
        self.edit("update",trials=[row],cards=cards)
        docs=self.root/".delivery"
        get=lambda:maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        finish=lambda:maintenance.trial_finish(flow,docs,maintenance.requirements(docs)["R01"])
        home=self.root/"test-home"
        folder=home/"sessions/2025/01/02"
        folder.mkdir(parents=True)
        thread="82000000-1000-4000-8000-000000000001"
        quote="本次暂缓大样本，\n保留正常导出核对"
        data=dict(quote=quote,items=[dict(trial=1,scope="大样本",resume="样本到位后补测",remaining="")])
        src=folder/("rollout-example-"+thread+".jsonl")
        def message(role):
            src.write_text(json.dumps(dict(type="response_item",timestamp="2025-01-02T05:00:00Z",
                payload=dict(role=role,type="message",content=[dict(type="input_text",text=quote)]))))
        with patch.dict("os.environ",CODEX_THREAD_ID=thread,CODEX_HOME=str(home)):
            message("assistant")
            with self.assertRaises(ValueError):
                self.edit("update",defer=data)
            message("user")
            for bad in (dict(data,quote="本次暂缓大样本，"),dict(data,thread="a"*36)):
                with self.assertRaises(ValueError):
                    self.edit("update",defer=bad)
            with self.assertRaises(ValueError):
                self.web("update",defer=data)
            with self.assertRaises(ValueError):
                self.edit("update",trials=[[row[0],"有条件通过",*row[2:]]],cards=cards)
            self.edit("update",defer=data)
            self.assertTrue(self.edit("update",defer=data)["unchanged"])
        self.assertTrue(finish()["ready"])
        self.assertEqual(get()["state"],"待验收")
        self.assertEqual(get()["trials"],[row])
        self.assertFalse(get()["checks"][1][0])
        self.assertEqual(get()["trialConditions"][row[0]]["status"],"有条件通过")
        self.assertEqual(get()["environments"]["[非页面] 验证"]["conditional"],1)
        task=maintenance.requirements(docs)["R01"]
        self.assertFalse(maintenance.consider_tradeoff(task,[],[row],{}))
        self.assertTrue(maintenance.consider_tradeoff(task,[],[[row[0],"失败","普通样本回归",row[3]]],{}))
        self.edit("update",trialRefs=[[1,"附录"]])
        self.assertTrue(finish()["ready"])
        self.web("accept",index=1)
        self.web("signoff",target="待发布",conclusion="已核对暂缓项")
        self.assertEqual(get()["state"],"待发布")
        report.write_text("原件变化")
        self.assertFalse(finish()["ready"])
        self.assertEqual(get()["state"],"待复验")
        self.assertNotIn(row[0],get().get("trialConditions",{}))

    def test_mixed_deferral_does_not_release_other_gaps(self):
        from unittest.mock import patch
        self.bind()
        row=["[非页面] 本机","未验证","计划",""]
        cards=[["trial",0,"版本甲","读取","完整"]]
        self.edit("update",trials=[row],cards=cards)
        report=self.root/"data.txt"
        report.write_text("缺两个条件")
        args=["R01","2","1","file",report.name]
        receipt=maintenance.run_trial(flow,self.root,args)
        row=[row[0],"部分通过","缺 A 和 B",receipt["receipt"]]
        self.edit("update",trials=[row],cards=cards)
        docs=self.root/".delivery"
        finish=lambda:maintenance.trial_finish(flow,docs,maintenance.requirements(docs)["R01"])
        with patch.object(maintenance,"decision_source",return_value="2025-01-02"):
            item=dict(trial=1,scope="A",resume="补样本",remaining="B")
            self.edit("update",defer=dict(quote="A 暂缓",items=[item]))
            self.assertFalse(finish()["ready"])
            self.assertIn("B",finish()["gaps"][0]["reasons"])
            with self.assertRaises(ValueError):
                self.edit("update",defer=dict(quote="A 暂缓",items=[dict(item,remaining="")]))
            receipt=maintenance.run_trial(flow,self.root,args)
            self.edit("update",trials=[[row[0],"失败","新故障",receipt["receipt"]]],cards=cards)
            self.assertFalse(finish()["ready"])
            self.assertNotIn("trialConditions",finish())
            with self.assertRaises(ValueError):
                self.edit("update",defer=dict(quote="A 暂缓",items=[dict(item,remaining="")]))

    def test_report_preview_is_bound_to_task_digest_and_local_images(self):
        self.bind()
        self.edit("update", trials=[["现场 · 实机","部分通过","已核对","缺图：命令行核对"]],
                  cards=[["trial",0,"版本","执行","成功"]])
        docs=self.root/".delivery"
        folder=docs/"evidence/files"
        folder.mkdir(parents=True,exist_ok=True)
        report=folder/"note.md"
        report.write_text("[前](start.png) [越界](../other.png) [链接](alias.png)\nhttps://example.test/")
        data=b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        (folder/"start.png").write_bytes(data)
        (folder/"alias.png").symlink_to(self.root/"AGENTS.md")
        self.edit("update",results=[[2,"核心业务","打开","已验证","当前版本样本",1,str(report.relative_to(self.root))]])
        key=model(self.root)["tasks"][0]["results"][0]["reportKey"]
        read=lambda *args: maintenance.result_report(flow,docs,"R01",key,*args)
        preview=read()
        self.assertNotIn("example.test",preview["text"])
        self.assertEqual(preview["images"],[["前","start.png"],["链接","alias.png"]])
        self.assertEqual(read("0"),data)
        with self.assertRaises(ValueError):
            read("1")
        with self.assertRaises(ValueError):
            maintenance.result_report(flow,docs,"R01","0"*64)
        report.write_text("已替换")
        with self.assertRaises(ValueError):
            read()
        self.assertNotIn("reportKey",model(self.root)["tasks"][0]["results"][0])

    def test_split_results_keep_gates_and_invalidate_changed_proof(self):
        self.bind()
        rows=[["现场 · 实机","部分通过","已核对","缺图：命令行核对"]]
        self.edit("update",trials=rows,cards=[["trial",0,"版本","执行","成功"]])
        path=self.root/".delivery/evidence/files/report.txt"
        path.parent.mkdir(parents=True,exist_ok=True)
        path.write_text("原始结果")
        proof=str(path.relative_to(self.root))
        entry=[2,"核心业务","打开","已验证","当前版本样本",1,proof]
        choice=[2,"专项场景","高负载","待取舍","需要额外资源",1]
        for bad in (entry[:-1],entry[:5]+[True,proof],[1]+entry[1:],entry[:-1]+["../bad"]):
            with self.assertRaises(ValueError):
                self.edit("update",results=[bad])
        self.assertIn("considerTradeoff",self.edit("update",results=[entry,choice]))
        task=model(self.root)["tasks"][0]
        self.assertFalse(task["finish"]["ready"])
        self.assertFalse(task["checks"][1][0])
        self.assertEqual(task["results"][0]["state"],"已验证")
        def ack():
            request=dict(op="update",id="R01",revision=maintenance.managed_revision(flow,self.root),resultAck=0)
            with flow.lock(flow.state(self.root)):
                maintenance.edit_requirement(flow,self.root,request,dashboard=True)
        with self.assertRaises(ValueError):
            self.edit("update",resultAck=0)
        ack()
        self.assertTrue(model(self.root)["tasks"][0]["results"][0]["confirmed"])
        self.assertFalse(model(self.root)["tasks"][0]["checks"][1][0])
        ack()
        self.assertNotIn("confirmed",model(self.root)["tasks"][0]["results"][0])
        path.write_text("替换")
        with self.assertRaises(ValueError):
            ack()
        self.assertEqual(model(self.root)["tasks"][0]["results"][0]["state"],"待复核")
        self.assertNotIn("considerTradeoff",self.edit("update",results=[choice],next="继续"))
        self.assertEqual(len(model(self.root)["tasks"][0]["results"]),2)

    def test_trial_environment_groups_are_optional_and_keyed_by_full_name(self):
        self.bind()
        rows=[[name,"未验证","计划",""] for name in ("场景甲 · 核对","场景乙 · 核对","场景丙 · 导出")]
        cards=[["trial",i,"候选","打开","检查"] for i in range(3)]
        self.edit("update",trials=rows,cards=cards)
        def view():
            return model(self.root)["tasks"][0]
        original=view()
        self.assertNotIn("trialEnvironments",original)
        for invalid in ({"甲":[1,2]}, {"甲":[1,2,3],"乙":[2]}, {"甲":[1,2,4]},
                        {"甲":[True,2,3]}, {"全部环境":[1,2,3]}, {"甲\n乙":[1,2,3]}):
            with self.assertRaises(ValueError):
                self.edit("update",trialEnvironments=invalid)
        self.edit("update",trialEnvironments={"联调":[1,3],"隔离":[2]})
        grouped=view()
        self.assertEqual(grouped["environments"]["联调"]["unverified"],2)
        self.assertEqual(grouped["environments"]["隔离"]["total"],1)
        for key in ("checks","trials","trialEvidence","cards"):
            self.assertEqual(original[key],grouped[key])
        self.edit("update",trials=rows[::-1]+[["新场景","未验证","计划",""]],cards=[["trial",3,"候选","查看","对照"]])
        self.assertEqual(view()["trialEnvironments"][rows[2][0]],"联调")
        self.assertEqual(view()["environments"]["未分组"]["total"],1)
        self.edit("update",trialEnvironments={})
        self.assertNotIn("trialEnvironments",view())
        self.assertIn("场景甲",view()["environments"])

    def test_run_target_and_summary_freshness(self):
        self.bind()
        docs=self.root/".delivery"
        row=["[非页面] 本机 · 核算","未验证","准备",""]
        cards=[["trial",0,"计划构建甲","查询","与台账一致"]]
        self.edit("update",trials=[row],cards=cards,validation="待执行",risk="待核实")
        def view():
            return maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        self.assertNotIn("summaryReview",view())
        (self.root/"result.tsv").write_text("3")
        def run():
            return maintenance.run_trial(flow,self.root,["R01","2","1","file","result.tsv"])["receipt"]
        receipt=run()
        passed=[row[0],"通过","一致",receipt]
        target=[receipt[4:-1],"构建乙","发布记录第 3 行"]
        self.edit("update",trials=[passed],cards=cards,trialTargets=[target])
        self.assertEqual(view()["trialTargets"][row[0]],target[1:])
        self.assertEqual(view()["summaryReview"],["validation","risk"])
        self.edit("update",validation="核算一致")
        self.assertEqual(view()["summaryReview"],["risk"])
        self.edit("update",risk="待核实")
        self.edit("update",trialRefs=[[1,"日志第 4 行"]])
        self.assertNotIn("summaryReview",view())
        before=(docs/"state/trial-runs.json").read_bytes()
        with self.assertRaisesRegex(ValueError,"不同版本"):
            self.edit("update",trialTargets=[[target[0],"其他","记录"]])
        self.assertEqual(before,(docs/"state/trial-runs.json").read_bytes())
        run()
        self.assertNotIn("trialTargets",view())
        with self.assertRaisesRegex(ValueError,"本轮取证"):
            self.edit("update",trialTargets=[target])

    def test_file_trial_and_append_only_references(self):
        self.bind()
        docs=self.root/".delivery"
        row=["[非页面] 本机 · 核算","未验证","准备",""]
        cards=[["trial",0,"构建甲","查询","与台账一致"]]
        self.edit("update",trials=[row],cards=cards)
        report=self.root/"result.tsv"
        report.write_text("expected\\tactual\n3\\t3\n")
        args=["R01","2","1","file"]
        def capture(name):
            return maintenance.run_trial(flow,self.root,args+[name])
        def finish():
            return maintenance.trial_finish(flow,docs,maintenance.requirements(docs)["R01"])
        (self.root/"link").symlink_to(report)
        for name in ("link","../result.tsv",".delivery/state/changes.json",str(report)):
            with self.assertRaises(ValueError):
                capture(name)
        receipt=capture(report.name)
        self.assertFalse(finish()["ready"])
        passed=[row[0],"通过","一致",receipt["receipt"]]
        with self.assertRaisesRegex(ValueError,"不能报通过"):
            self.edit("update",trials=[passed],cards=[["trial",0,"构建乙","查询","一致"]])
        self.edit("update",trials=[passed],cards=cards)
        self.assertTrue(finish()["ready"])
        self.assertEqual(finish()["proofs"],[dict(number=1,item=2,images=0,file=report.name)])
        run=docs/"state/trial-runs.json"
        saved=run.read_bytes()
        self.edit("update",trialRefs=[[1,"日志第 4 行"]])
        self.assertTrue(self.edit("update",trialRefs=[[1,"日志第 4 行"]])["unchanged"])
        self.assertTrue(finish()["ready"])
        self.assertEqual(saved,run.read_bytes())
        t=maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(t["trialRefs"],{"1":["日志第 4 行"]})
        self.assertEqual(t["environments"]["[非页面] 本机"]["passed"],1)
        self.edit("update",trialEnvironments={"隔离":[1]})
        self.assertEqual(model(self.root)["tasks"][0]["environments"]["隔离"]["passed"],1)
        self.assertTrue(finish()["ready"])
        self.assertEqual(saved,run.read_bytes())
        self.assertFalse(t["checks"][1][0])
        for refs in ([[0,"错误"]],[[1,receipt["receipt"]]],[[1,"两行\n文字"]]):
            with self.assertRaises(ValueError):
                self.edit("update",trialRefs=refs)
        with self.assertRaisesRegex(ValueError,"不能报通过"):
            self.edit("update",trials=[[row[0],"通过","更换结果",passed[3]]],cards=cards)
        rev=maintenance.managed_revision(flow,self.root)
        report.write_text("changed")
        self.assertNotEqual(rev,maintenance.managed_revision(flow,self.root))
        self.assertFalse(finish()["ready"])
        report.unlink()
        self.assertFalse(finish()["ready"])
        self.assertFalse(finish()["proofs"])

    def test_capture_failure_is_not_a_business_failure(self):
        from unittest.mock import patch
        from contextlib import redirect_stdout
        import io
        self.bind()
        row=["浏览器","未验证","准备",""]
        self.edit("update",trials=[row],cards=[["trial",0,"甲","打开","可见"]])
        script=self.root/"case.cjs"
        script.write_text("void 0")
        args=["R01","2","1"]
        with self.assertRaisesRegex(ValueError,"浏览器范围"):
            maintenance.run_trial(flow,self.root,args+["file",script.name])
        for ready,code,reason in [(False,1,"工具未就绪"),(True,1,"脚本异常"),(True,0,"取证缺图")]:
            real_run = subprocess.run
            def run(cmd,cwd=None,**kwargs):
                if cmd[0] != "node":
                    return real_run(cmd, **kwargs)
                if ready:
                    (Path(cmd[2]).parent/"ready").touch()
                return subprocess.CompletedProcess(cmd,code)
            with patch("subprocess.run",run),redirect_stdout(io.StringIO()),self.assertRaisesRegex(ValueError,reason):
                maintenance.run_trial(flow,self.root,args+["http://localhost",".result",str(script)])
            t=maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
            self.assertEqual(t["trials"],[row])
            self.assertIn(reason,t["trialEvidence"][0])
        self.assertEqual(len(maintenance.stored(self.root/".delivery","trial-runs.json")["R01"]),3)

    def test_trial_image_must_match_current_row_and_run(self):
        self.bind()
        docs=self.root/".delivery"
        row=["浏览器","未验证","准备",""]
        cards=[["trial",0,"候选版","打开","结果一致"]]
        self.edit("update",trials=[row],cards=cards)
        run="a"*24
        image=maintenance.capture(flow,self.root,"R01",dict(standard="实机",action="打开",environment="浏览器",failed=False,
            png="iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="),run=run)
        entry=dict(run=run,trial=row,environment=row[0],standard="实机",status="已留现场截图",images=[image["key"]])
        path=docs/"state/trial-runs.json"
        flow.save(path,{"R01":[entry]})
        get=lambda: maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]["trialEvidence"][0]
        self.assertIn("待核对",get())
        with self.assertRaisesRegex(ValueError,"不能报通过"):
            self.edit("update",trials=[["浏览器","通过","核对","旧图"]],cards=cards)
        with self.assertRaisesRegex(ValueError,"未核齐"):
            self.edit("edit",state="待验收",title="示例",next="越过证据")
        row=["浏览器","通过","核对","[实机 "+run+"]"]
        self.edit("update",trials=[row],cards=cards)
        self.assertEqual(get(),"已留现场截图")
        with self.assertRaisesRegex(ValueError,"不能报通过"):
            self.edit("update",trials=[["浏览器","通过","不同结果",row[3]]],cards=cards)
        def finish():
            return subprocess.run([sys.executable,"-IB",flow.__file__,"finish","R01"],cwd=self.root,capture_output=True,text=True)
        self.assertTrue(json.loads(finish().stdout)["ready"])
        saved=path.read_bytes()
        self.edit("update",trialRefs=[[1,"操作日志 · 第 2 轮"]])
        self.assertEqual(get(),"已留现场截图")
        self.assertEqual(saved,path.read_bytes())
        self.assertTrue(json.loads(finish().stdout)["ready"])
        flow.save(path,{"R01":[dict(entry,bound=row,status="脚本失败，已留现场截图")]})
        current=model(self.root)["tasks"][0]
        summary=current["environments"]["浏览器"]
        self.assertEqual((summary["passed"],summary["images"],summary["documented"]),(0,1,1))
        self.assertFalse(json.loads(finish().stdout)["ready"])
        path.write_bytes(saved)
        self.edit("edit",state="待验收",title="示例",next="确认")
        self.assertEqual(model(self.root)["tasks"][0]["state"],"待验收")
        before=self.check.read_bytes()
        rev=maintenance.managed_revision(flow,self.root)
        (docs/"evidence/screens/R01"/(image["key"]+".png")).unlink()
        self.assertNotEqual(rev,maintenance.managed_revision(flow,self.root))
        self.assertEqual(model(self.root)["tasks"][0]["state"],"待复验")
        self.assertEqual(maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]["state"],"待复验")
        self.assertEqual(maintenance.next_turn(flow,self.root)["active"]["R01"]["state"],"待复验")
        self.assertEqual(before,self.check.read_bytes())
        self.assertIn("损坏",get())
        failed=finish()
        self.assertNotEqual(failed.returncode,0)
        self.assertFalse(json.loads(failed.stdout)["ready"])

    def test_trials_separate_from_business_acceptance(self):
        self.bind()
        get=lambda: maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        old=get()
        self.edit("update",phases=[["开发","已完成","已核实"]])
        self.assertEqual(get()["state"],"待复验")
        with self.assertRaisesRegex(ValueError,"依据"):
            self.edit("update",trials=[["预览","通过","符合",""]])
        rows=[["预览","失败","超时","日志"],["线上","未验证","未上线",""]]
        cards=[["trial",i,"候选版","打开","可见"] for i in range(2)]
        with self.assertRaisesRegex(ValueError,"模板"):
            self.edit("update",trials=rows)
        with self.assertRaisesRegex(ValueError,"缺图"):
            self.edit("update",trials=rows,cards=cards)
        rows[0][3]="日志 · 缺图：页面断连"
        self.edit("update",trials=rows,cards=cards)
        self.assertEqual(get()["state"],"待复验")
        self.assertEqual(get()["trials"],rows)
        with self.assertRaisesRegex(ValueError,"保留"):
            self.edit("update",trials=rows[:1])
        with self.assertRaisesRegex(ValueError,"不能报通过"):
            self.edit("update",trials=[rows[0],["线上","通过","一致","记录"]],cards=cards)
        self.assertEqual(get()["trialEvidence"],["已实测，缺现场截图","暂无现场截图"])
        self.assertEqual(get()["checks"],old["checks"])
        self.assertTrue(self.edit("update",trials=rows)["unchanged"])

    def test_owner_feedback_follows_standard_and_survives_update(self):
        from unittest.mock import patch
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待验收"))
        def read():
            return maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        def check(session):
            with patch.dict("os.environ",CODEX_THREAD_ID=session):
                return maintenance.turn_check(flow,self.root,True)
        for name in ("one","two"):
            check(name)
        with self.assertRaises(ValueError):
            self.edit("feedback",index=0,message="小数位不对")
        self.web("feedback",index=0,message="小数位不对")
        for name in ("one","two"):
            self.assertEqual(check(name)["changed"]["R01"]["feedback"][0]["standard"],"本机")
            self.assertEqual(check(name),"unchanged")
        self.assertEqual(read()["done"],0)
        for op,fields in [("remove",{}),("replace",dict(text="不同")),("toggle",dict(checked=True))]:
            with self.assertRaisesRegex(ValueError,"整改"):
                self.edit(op,index=0,**fields)
        self.edit("update",validation="新证据，复查格式",next="请负责人复核")
        self.assertEqual(read()["feedback"][0]["message"],"小数位不对")
        self.web("accept",index=0)
        self.assertNotIn("feedback",read())
        self.assertIn("小数位不对",self.check.read_text())
        self.assertIn("整改复核通过",self.check.read_text())

    def web(self, op, **fields):
        request=dict(op=op,id="R01",revision=maintenance.managed_revision(flow,self.root),**fields)
        with flow.lock(flow.state(self.root)):
            return maintenance.edit_requirement(flow,self.root,request,dashboard=True)

    def test_release_requires_current_owner_signoff(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待验收"))
        with self.assertRaisesRegex(ValueError,"待发布"):
            self.edit("edit",state="待发布",title="示例",spec="目标",next="等候")
        self.web("accept",index=1)
        self.web("signoff",target="待发布",conclusion="保留条件")
        get=lambda: maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.edit("update",next="另行安排发布")
        self.assertEqual(get()["signoff"]["conclusion"],"保留条件")
        self.edit("toggle",index=0,checked=False)
        self.assertNotIn("signoff",get())
        self.assertEqual(get()["state"],"待复验")
        self.assertIn("保留条件",self.check.read_text())

    def test_release_reopens_on_real_failure_or_resumed_work(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待验收"))
        self.web("accept",index=1)
        self.web("signoff",target="待发布",conclusion="原版已确认")
        self.edit("update",validation="仅补充测试记录")
        def current():
            return maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.assertIn("signoff",current())
        self.edit("update",trials=[["现场","失败","超时","缺图：断连"]],
                  cards=[["trial",0,"新版本","打开","成功"]],next="复查响应")
        self.assertNotIn("signoff",current())
        self.assertEqual(current()["state"],"待复验")
        self.assertEqual(current()["next"],"复查响应")
        self.assertIn("原版已确认",self.check.read_text())

    def test_direct_change_projects_stale_signoff_without_writing(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待验收"))
        self.web("accept",index=1)
        self.web("signoff",target="待发布",conclusion="原先通过")
        saved=self.check.read_text()
        for row,expected in [('实机验收：[["现场","失败","超时","日志"]]','待复验'),
                             ('开发阶段：[["重做","进行中","记录"]]','进行中')]:
            content=row+"\n"+saved
            self.check.write_text(content)
            for task in [maintenance.resume_view(flow,self.root,"R01")["active"]["R01"],
                         maintenance.editor_view(flow,self.root)["tasks"][0]]:
                self.assertNotIn("signoff",task)
                self.assertEqual(task["state"],expected)
            self.assertEqual(self.check.read_text(),content)

    def test_resumed_phase_invalidates_release(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待验收"))
        self.web("accept",index=1)
        self.web("signoff",target="待发布",conclusion="原版已确认")
        self.edit("update",phases=[["开发","进行中","新增工作"]])
        self.assertEqual(maintenance.requirements(self.root/".delivery")["R01"]["state"],"进行中")
        self.assertNotIn("验收回执：",self.check.read_text())

    def test_tradeoff_owner_only_preserves_failed_and_open_items(self):
        from unittest.mock import patch
        self.bind()
        self.edit("update",groups=[dict(index=1,steps=[[False,"复验","缺环境"]])],
                  trials=[["本机","失败","第一次超时","缺图：进程中断"]],
                  cards=[["trial",0,"测试版","提交","有结果"]])
        def brief():
            with patch.dict("os.environ",CODEX_THREAD_ID="example"):
                return maintenance.turn_check(flow,self.root,True)
        def read():
            return maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        brief()
        before = model(self.root)["tasks"][0]
        proposal=dict(scope="只交付单页",evidence="单页用例 A 通过",cost="全量需额外环境",
                      risk="多页曾超时",remaining="多页保留失败，环境就绪后复验")
        first=self.edit("update",tradeoff=proposal)
        self.assertEqual(brief()["changed"]["R01"]["tradeoff"],"待负责人决定")
        self.assertEqual(brief(),"unchanged")
        self.assertEqual(read()["tradeoff"]["remaining"],proposal["remaining"])
        self.assertTrue(self.edit("update",tradeoff=proposal)["unchanged"])
        with self.assertRaises(ValueError):
            self.edit("stageDecision",choice="同意阶段性交付")
        with self.assertRaises(ValueError):
            self.web("stageDecision",choice="通过")
        with self.assertRaises(ValueError):
            self.edit("update",tradeoff=dict(proposal,status="同意阶段性交付"))
        self.edit("update",next="继续独立项")
        with self.assertRaises(maintenance.StaleEdit):
            maintenance.edit_requirement(flow,self.root,dict(op="stageDecision",id="R01",
                choice="同意阶段性交付",revision=first["revision"]),dashboard=True)
        self.web("stageDecision",choice="同意阶段性交付")
        self.assertEqual(brief()["changed"]["R01"]["tradeoff"],"同意阶段性交付")
        self.assertEqual(brief(),"unchanged")
        after=model(self.root)["tasks"][0]
        for key in ("spec","checks","steps","trials","state","done","development"):
            self.assertEqual(before[key],after[key])
        self.assertFalse(maintenance.trial_finish(flow,self.root/".delivery",after)["ready"])
        with self.assertRaises(ValueError):
            self.web("signoff",target="已完成",conclusion="不应通过")
        with self.assertRaises(ValueError):
            self.web("stageDecision",choice="继续验证")
        self.assertTrue(self.edit("update",tradeoff=proposal)["unchanged"])
        self.edit("update",risk="发现新风险")
        self.assertEqual(read()["tradeoff"]["status"],"同意阶段性交付")
        self.assertIn("风险",read()["tradeoff"]["review"])
        self.assertTrue(self.edit("update",tradeoff=proposal)["unchanged"])
        self.assertIn("同意阶段性交付",self.check.read_text())
        self.edit("update",tradeoff=dict(proposal,risk="新风险"))
        self.web("stageDecision",choice="继续验证")
        self.assertEqual(read()["tradeoff"]["status"],"继续验证")

    def test_external_note_does_not_override_proof_or_create_credit(self):
        task=dict(id="R01",state="进行中",checks=[[False,"甲"]],cards={"trial0":[]},
                  trials=[["A","通过","核对",""]],review={"openDecisions":[]},steps=[[]],
                  _results=[dict(title="外部",state="缺环境")])
        rows=[dict(title="外部",state="缺环境",check=1,trial=1)]
        result=maintenance.finish_from_proofs(task,["已留现场截图"],{"A":dict(standard="甲",images=["图"])},rows)
        self.assertTrue(result["ready"])
        self.assertIn("外部",result["feasibility"])
        self.assertFalse(task["checks"][0][0])
        task["trials"][0][1]="未验证"
        self.assertFalse(maintenance.finish_from_proofs(task,["未验证"],{},rows)["ready"])

    def test_finish_counts_verified_items_not_successful_runs(self):
        from unittest.mock import patch
        task=dict(id="R01",checks=[[False,"甲"],[False,"乙"]],cards={"trial0":[],"trial1":[]},
                  trials=[["A","通过","核对",""],["B","通过","核对",""]])
        def status(f,docs,t,verified,ledger):
            for row in t["trials"]:
                verified[row[0]]=dict(standard="甲",images=["图"])
            return ["已留现场截图"]*2
        with patch.object(maintenance,"trial_status",status):
            result=maintenance.trial_finish(flow,self.root/".delivery",task)
            self.assertTrue(result["ready"])
            self.assertIn("1/2 个验收主项",result["conclusion"])
            self.assertIn("不据此认定整体达标",result["conclusion"])
            self.assertFalse(any(x[0] for x in task["checks"]))
            task["trials"][0][1]="失败"
            result=maintenance.trial_finish(flow,self.root/".delivery",task)
            self.assertFalse(result["ready"])
            self.assertNotIn("本轮凭据",result["conclusion"])

    def test_planning_review_follows_dashboard_without_changing_lint(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待确认").replace("[x] 本机","[ ] 本机"))
        def apply(**data):
            data["revision"]=maintenance.managed_revision(flow,self.root)
            return json.loads(subprocess.check_output(
                [sys.executable,"-IB",flow.__file__,"update","R01","--apply"],
                cwd=self.root,text=True,input=json.dumps(data)))
        groups=[dict(index=1,steps=[[False,"示例",""]])]
        result=apply(groups=groups)
        self.assertEqual(next(iter(result)), "planningReview")
        prefix=json.dumps(result,ensure_ascii=False)[:100]
        for text in ("直接补齐","原因和后续安排","不强拆"):
            self.assertIn(text,prefix)
        self.assertIn("未拆子项 1。",result["planningReview"])
        self.assertIn("未登记正式自测",result["planningReview"])
        self.assertNotIn("planningReview",apply(groups=groups))
        self.assertNotIn("planningReview",apply(next="准备样本"))
        self.assertNotIn("planningReview",apply(progress=[[2,1,False,"待核"]]))
        self.assertNotIn("planningReview",apply(validation="核对资料"))
        self.assertNotIn("planningReview",apply(phases=[["实施","进行中","开工"]]))

    def test_planning_review_excludes_ambiguous_research_and_active_work(self):
        task=dict(state="待开发",checks=[[False,"甲"],[False,"乙"]],
                  steps=[[[False,"步骤",""]],[[False,"步骤",""]]],phases=[["实施","未开始",""]],
                  review={"openDecisions":[]},cards={"acceptance0":["简名 · 说明","做","查"]},
                  trials=[["样本 · 简名","未验证","",""],["环境 · 乙","未验证","",""]])
        review=lambda **kw:maintenance.planning_review(dict(task,**kw),{"reframe":{}})
        self.assertIsNone(review())
        self.assertIn("待决 D2",review(review={"openDecisions":["D2"]}))
        self.assertIn("未关联自测的主项 2",review(research={"环境 · 乙":"调研"}))
        note=review(cards={"acceptance0":["乙","做","查"]})
        self.assertIn("2 组自测未唯一关联",note)
        self.assertIn("未关联自测的主项 1、2",note)
        self.assertIsNone(review(state="进行中",steps=[[],[]]))
        self.assertIsNone(review(steps=[[],[]],trials=[["样本","失败","错误",""]]))
        self.assertIsNone(review(steps=[[],[]],phases=[["开发","已完成","完成"]]))

    def test_closeout_only_at_verification_boundary(self):
        self.bind()
        def apply(**fields):
            fields["revision"]=maintenance.managed_revision(flow,self.root)
            return json.loads(subprocess.check_output(
                [sys.executable,"-IB",flow.__file__,"update","R01","--apply"],
                cwd=self.root,text=True,input=json.dumps(fields)))
        self.edit("update",groups=[dict(index=1,steps=[[False,"验证边界",""]])],
            phases=[["实现","进行中","验证中"]],
            trials=[["样本","部分通过","仍缺一类","缺图：未取得"]],
            cards=[["trial",0,"候选","打开","可见"]])
        for fields in [dict(next="继续"),dict(validation="进行中"),dict(trialRefs=[[1,"报告甲"]])]:
            self.assertNotIn("considerTradeoff",apply(**fields))
        summary=apply(validation="原样本已核",risk="仍缺外部样本",next="复核")
        self.assertEqual(next(iter(summary)), "considerTradeoff")
        prefix=json.dumps(summary,ensure_ascii=False,indent=2)[:125]
        for term in ("大白话","建议怎么选","代价","请负责人决定","已答复不重问"):
            self.assertIn(term,prefix)
        self.assertIn("开发子项未完成 1 项",summary["considerTradeoff"])
        self.assertIn("不能正式业务验收",summary["considerTradeoff"])
        self.assertIn("开发子项未完成 1 项（2.1）",summary["considerTradeoff"])
        self.assertIn("正式实测未齐 1 组（1）",summary["considerTradeoff"])
        self.assertIn("开发阶段未完成 1 个",summary["considerTradeoff"])
        self.assertIn("剩余阻塞与风险",summary["considerTradeoff"])
        self.assertNotIn("仍缺外部样本",summary["considerTradeoff"])
        self.assertNotIn("considerTradeoff",apply(validation="补一次对照",risk="仍缺外部样本"))
        stage=apply(phases=[["实现","已完成","已复核"]])
        self.assertIn("另核授权",stage["considerTradeoff"])
        self.assertNotIn("considerTradeoff",apply(phases=[["实现","已完成","追加说明"]]))
        def finish():
            rev=maintenance.managed_revision(flow,self.root)
            p=subprocess.run([sys.executable,"-IB",flow.__file__,"finish","R01"],
                cwd=self.root,text=True,capture_output=True)
            self.assertNotEqual(p.returncode,0)
            result=json.loads(p.stdout)
            self.assertFalse(result["ready"])
            self.assertIn(result["closeout"],p.stderr)
            self.assertEqual(rev,maintenance.managed_revision(flow,self.root))
            return result["closeout"]
        self.assertIn("负责人决定",finish())
        apply(tradeoff=dict(scope="先评审",evidence="报告甲",cost="需要外部样本",
                            risk="覆盖不足",remaining="未开放验收，补样本后复验"))
        self.assertIn("不重复提案",finish())
        self.web("stageDecision",choice="继续验证")
        self.assertIn("不重复询问",finish())
        apply(risk="新发现的限制")
        self.assertIn("先核对影响",finish())

    def test_closeout_distinguishes_existing_proof_from_unrecorded_runs(self):
        task=dict(state="进行中",steps=[])
        gaps=[dict(number=n,reasons=[reason]) for n,reason in enumerate(
            ("部分通过","失败","已留图，待核对本轮结果","已留文件，待核对本轮结果",
             "截图缺失或已损坏","实机取证中，尚未完成","证据文件缺失或摘要变化"),1)]
        finish=dict(gaps=gaps,proofs=[dict(number=n) for n in (1,2,8)])
        note=maintenance.closeout(task,finish)
        self.assertIn("实测 1、2 已有证据",note)
        self.assertIn("实测 3、4 已取证",note)
        self.assertIn("正式实测未齐 7 组",note)
        self.assertIn("不能正式业务验收",note)
        self.assertIn("大白话",note[:60])
        agreed=dict(task,tradeoff=dict(scope="甲",status="继续验证"))
        self.assertIn("不重复询问",maintenance.closeout(agreed,finish)[:35])
        self.assertNotIn("请负责人决定",maintenance.closeout(agreed,finish))

    def test_closeout_separates_independent_gates_and_limits_receipt(self):
        task=dict(state="阻塞",steps=[[[False,"内部说明","原证据"]]*10],
                  review={"openDecisions":["D01"]},phases=[["甲","已完成",""]])
        finish=dict(gaps=[{"number":i} for i in range(2,12)],trialConditions={"甲":{}})
        note=maintenance.closeout(task,finish)
        self.assertIn("1.8等",note)
        self.assertNotIn("1.9",note)
        self.assertIn("未齐 10 组（2、3、4、5、6、7、8、9等）",note)
        self.assertIn("待决 1 项",note)
        self.assertIn("有效暂缓范围不重问",note)
        self.assertNotIn("内部说明",note)
        self.assertNotIn("开发阶段未完成",note)
        self.assertIn("能推进到哪一步",note)

    def test_risk_receipt_without_trials_keeps_development_context(self):
        self.bind()
        self.edit("update",groups=[dict(index=1,steps=[[False,"本机",""]])])
        data=dict(revision=maintenance.managed_revision(flow,self.root),risk="等外部系统")
        result=json.loads(subprocess.check_output(
            [sys.executable,"-IB",flow.__file__,"update","R01","--apply"],
            cwd=self.root,text=True,input=json.dumps(data)))
        self.assertNotIn("finish",result)
        self.assertIn("2.1",result["considerTradeoff"])
        self.assertNotIn("正式实测未齐",result["considerTradeoff"])
        stage=self.edit("update",phases=[["实施","已完成","交付前核对"]])
        self.assertIn("considerTradeoff",stage)
        self.assertNotIn("considerTradeoff",self.edit("update",phases=[["实施","已完成","补充说明"]]))

    def test_closeout_keeps_research_and_completed_scopes_quiet(self):
        t=dict(state="进行中",steps=[[]])
        self.assertIsNone(maintenance.closeout(t,dict(gaps=[])))
        t["steps"]=[[[False,"仍需核对",""]]]
        self.assertNotIn("不能正式业务验收",maintenance.closeout(t,dict(gaps=[])))
        for state in ("待开发","已完成","待发布","已归档"):
            self.assertIsNone(maintenance.closeout(dict(t,state=state),dict(gaps=[{}])))
        self.assertIsNone(maintenance.closeout(dict(t,signoff={"target":"已完成"}),dict(gaps=[{}])))

    def test_tradeoff_recheck_and_inline_batch(self):
        self.bind()
        proposal=dict(scope="只展示摘要",evidence="验证 A",cost="需要外部样本",
                      risk="详细项待验证",remaining="保留未验，待样本")
        def apply(**fields):
            fields["revision"]=maintenance.managed_revision(flow,self.root)
            return json.loads(subprocess.check_output(
                [sys.executable, "-IB", flow.__file__, "update", "R01", "--apply"],
                cwd=self.root, text=True, input=json.dumps(fields)))
        self.assertNotIn("considerTradeoff",apply(validation="正常验证"))
        batch=apply(validation="新增验证",risk="普通进展仍缺样本")
        self.assertNotIn("considerTradeoff",batch)
        self.assertIn("risk",batch["readback"]["verified"])
        self.assertIn("considerTradeoff",apply(phases=[["实施","阻塞","环境未就绪"]]))
        self.assertNotIn("considerTradeoff",apply(next="做独立项"))
        cards=[["trial",0,"测试版","查看","有结果"]]
        def trial(note):
            return apply(trials=[["本机","部分通过",note,"缺图：非页面"]],cards=cards)
        self.assertNotIn("considerTradeoff",trial("验证甲"))
        self.assertNotIn("considerTradeoff",trial("验证乙"))
        self.assertNotIn("considerTradeoff",trial("验证乙"))
        apply(groups=[dict(index=1,steps=[[False,"覆盖",""]])])
        r=apply(tradeoff=proposal,risk="说明剩余风险",progress=[[2,1,False,"未齐"]])
        self.assertEqual(r["tradeoff"],"待负责人决定")
        self.edit("update",progress=[[2,1,False,"样本已变"]])
        with self.assertRaises(ValueError):
            self.web("stageDecision",choice="同意阶段性交付")
        for extra in [dict(cost=""),dict(scope="原文\n换行"),dict(unknown="多余")]:
            with self.assertRaises(ValueError):
                self.edit("update",tradeoff=dict(proposal,**extra))

    def test_tradeoff_scoped_resume_and_risk(self):
        self.bind()
        self.edit("update",groups=[dict(index=0,steps=[[False,"独立验证",""]])])
        p=dict(scope="摘要",evidence="样本甲",cost="缺少多页环境",risk="超时",
               remaining="第 2 项等环境恢复再验",items=[2])
        for invalid in [[],[True],[3],[2,2],["2"]]:
            with self.assertRaises(ValueError):
                self.edit("update",tradeoff=dict(p,items=invalid))
        self.edit("update",tradeoff=p)
        self.web("stageDecision",choice="同意阶段性交付")
        def read():
            return maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]["tradeoff"]
        initial=read()
        self.assertNotIn("context",initial)
        self.edit("update",design="补充无关设计",progress=[[1,1,True,"通过"]])
        self.edit("replace",index=0,text="其他标准")
        self.assertEqual(initial,read())
        with self.assertRaises(ValueError):
            self.edit("update",tradeoff=dict(p,cost="改写同一建议"))
        self.edit("replace",index=1,text="新要求")
        self.assertEqual(read()["remaining"],p["remaining"])
        self.assertIn("范围",read()["review"])
        self.assertEqual(read()["status"],"同意阶段性交付")

    def test_tradeoff_internal_signal_is_not_a_user_decision(self):
        self.bind()
        def update(**kw): return self.edit("update",**kw)
        self.assertIn("considerTradeoff",update(risk="外部样本无法取得"))
        self.assertNotIn("considerTradeoff",update(risk="外部样本无法取得",next="独立进展"))
        p=dict(scope="导出",evidence="样本",cost="外部环境",risk="大文件",remaining="待复测")
        update(tradeoff=p)
        self.assertIn("considerTradeoff",update(phases=[["导出","阻塞","环境缺失"]]))
        self.assertNotIn("considerTradeoff",update(phases=[["导出","阻塞","说明更新"]]))
        with self.assertRaises(ValueError):
            self.web("stageDecision",choice="同意阶段性交付")
        t=dict(phases=[],trials=[["本机","通过","甲","A"]],research={})
        self.assertTrue(maintenance.consider_tradeoff(t,[],[["本机","部分通过","乙","B"]],{}))
        self.assertFalse(maintenance.consider_tradeoff(t,[],[["本机","失败","乙","B"]],{"本机":"调研"}))

    def test_legacy_tradeoff_migrates_on_write_only(self):
        self.bind()
        p=dict(scope="单页",evidence="样本",cost="环境",risk="多页",remaining="待补")
        self.edit("update",tradeoff=p)
        self.web("stageDecision",choice="继续验证")
        text=self.check.read_text()
        raw=maintenance.field(text,"交付取舍")
        record=json.loads(raw)
        record.pop("context")
        legacy=text.replace(raw,json.dumps(record,ensure_ascii=False))
        self.check.write_text(legacy)
        self.assertEqual(model(self.root)["tasks"][0]["tradeoff"]["status"],"继续验证")
        self.assertEqual(self.check.read_text(),legacy)
        self.edit("update",design="说明")
        self.assertNotIn("review",model(self.root)["tasks"][0]["tradeoff"])
        self.edit("update",risk="新增限制",tradeoff=dict(p,risk="新增限制"))
        self.assertEqual(model(self.root)["tasks"][0]["tradeoff"]["status"],"待负责人决定")

    def test_owner_signoff_is_explicit(self):
        self.bind()
        fields=dict(target="已完成",conclusion="接受验证范围")
        with self.assertRaises(ValueError):
            self.web("signoff",**fields)
        self.check.write_text(self.check.read_text().replace("待复验","待验收"))
        with self.assertRaises(ValueError):
            self.web("signoff",**fields)
        rev=maintenance.managed_revision(flow,self.root)
        self.web("accept",index=1)
        self.assertIn("状态：待验收",self.check.read_text())
        with self.assertRaises(maintenance.StaleEdit):
            maintenance.edit_requirement(flow,self.root,dict(op="signoff",id="R01",revision=rev,**fields),dashboard=True)
        with self.assertRaises(ValueError):
            self.edit("signoff",**fields)
        self.web("signoff",**fields)
        self.assertIn("状态：已完成",self.check.read_text())
        self.assertIn("接受验证范围",self.check.read_text())
        self.assertIn("旧结论",self.check.read_text())

    def test_completion_snapshot_is_not_current_progress(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","进行中"))
        get=lambda: maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.edit("update",completion="回归完成，未发布",next="等测试环境")
        task=maintenance.requirements(self.root/".delivery")["R01"]
        self.assertEqual(task["completion"],"开发已完成")
        self.assertEqual(task["completionHistory"]["basis"],"回归完成，未发布")
        self.assertIn("待核实",get()["completion"])
        for current in ("已发布到测试区","测试区已回退"):
            self.edit("update",implementation=current)
            brief=get()
            self.assertEqual(brief["owner"]["implementation"],current)
            self.assertNotIn("未发布",str(brief))
            full=maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
            self.assertEqual(full.pop("completionHistory")["basis"],"回归完成，未发布")
            self.assertNotIn("未发布",str(full))
        self.assertIn("回归完成，未发布",self.check.read_text())

    def test_unplanned_completion_is_not_acceptance(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","进行中"))
        get=lambda: maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        with self.assertRaises(ValueError):
            self.edit("update",completion=True)
        self.edit("update",completion="模块完成，见回归记录",next="等测试环境")
        self.assertEqual(get()["state"],"待复验")
        self.assertEqual(get()["done"],1)
        self.edit("update",next="补充验证")
        self.assertIn("completion",get())
        self.check.write_text(self.check.read_text().replace("实机","新增业务范围"))
        self.assertIn("待核对",get()["completion"])
        self.edit("update",completion=False)
        self.assertEqual(get()["state"],"进行中")
        self.assertNotIn("completion",get())
        with self.assertRaises(ValueError):
            self.edit("update",phases=[["开发","进行中","依据"]],completion="测试")
        self.assertNotIn("completion",get())

    def test_environment_summary_keeps_partial_failure_and_research_separate(self):
        self.bind()
        rows=[["原型","部分通过","试用","截图"],["本地 · a","部分通过","对照","记录"],
              ["本地 · b","失败","失败","回执"],["目标 · a","未验证","待核",""]]
        self.check.write_text('调研依据：{"原型":"现状"}\n实机验收：'+json.dumps(rows,ensure_ascii=False)+"\n"+self.check.read_text())
        data=maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]["environments"]
        self.assertEqual(set(data),{"本地","目标"})
        self.assertEqual(data["本地"],dict(total=2,passed=0,partial=1,failed=1,unverified=0,documented=0,images=0))
        self.assertEqual(data["目标"]["unverified"],1)

    def test_phase_plan_has_independent_evidence_and_revision(self):
        self.bind()
        self.check.write_text(self.check.read_text().replace("待复验","待确认"))
        get = lambda: maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        old=get()
        with self.assertRaisesRegex(ValueError,"依据"):
            self.edit("update", phases=[["阶段","已完成",""]])
        phases=[["准备","已完成","原始验证"],["实现","进行中","仅做隔离开发"]]
        self.edit("update",phases=phases)
        new=get()
        self.assertEqual(new["state"],"进行中")
        self.assertEqual(new["checks"],old["checks"])
        self.assertNotEqual(new["checkHash"],old["checkHash"])
        self.assertTrue(self.edit("update",phases=phases)["unchanged"])
        with self.assertRaisesRegex(ValueError,"阶段计划"):
            self.edit("update",phases=phases[:1])

    def test_owner_review_stages_do_not_infer_implementation(self):
        self.bind()
        get = lambda: maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        original = get()
        self.edit("update",groups=[dict(index=1,steps=[[True,"准备样本","核对原样"]])])
        sampled = get()
        self.assertEqual(sampled["review"]["withSteps"], [2])
        self.assertEqual(sampled["review"]["stepEvidence"],1)
        self.assertNotIn("implementation",sampled.get("owner",{}))
        fields = dict(design="待讨论",implementation="尚未实现",validation="只核对了基线")
        self.edit("update",**fields)
        current = get()
        self.assertEqual(current["owner"],fields)
        self.assertNotEqual(sampled["checkHash"],current["checkHash"])
        self.assertTrue(self.edit("update",**fields)["unchanged"])
        self.assertNotIn("review",maintenance.next_turn(flow,self.root)["active"]["R01"])
        self.assertEqual(original["checks"],current["checks"])
        self.assertEqual(model(self.root)["tasks"][0]["owner"],fields)
        self.edit("edit",title=current["title"],state=current["state"],next=current["next"],design="")
        self.assertNotIn("design",get()["owner"])
        self.assertIn("核对原样", self.check.read_text())
        with self.assertRaises(ValueError):
            self.edit("update",implementation="虚构\n状态：已完成")

    @unittest.skipUnless(shutil.which("node"), "可选的看板脚本回归需要 Node")
    def test_overview_evidence_linking(self):
        html=Path(maintenance.__file__).with_name("board.html").read_text()
        source=html[html.index("function shotsFor("):html.index("function gallery(")]
        source+=html[html.index("const researchRow="):html.index("function addTrialRef(")]
        source+=html[html.index("function proofItems("):html.index("function itemDetail(")]
        subprocess.run(["node","-"],input=source+r"""
const assert=require("node:assert/strict"),goalSeparator=" ｜用户目标：";
const t={checks:[[false,"下载"],[false,"核对参数"]],steps:[[],[[true,"验证","传输测试"]]],
  cards:{acceptance0:["导出 · 测试"]},research:{调研:"旧版"},
  trials:[["本地 · 文件","部分通过","输出正确","回执"],["线上 · 导出","未验证","待测",""],["调研","部分通过"]],
  currentImages:{"本地 · 文件":{standard:"下载",images:["same"],run:"new"}},
  screens:["new","old"].map(run=>({key:"same",environment:"本地 · 文件",standard:"下载",run}))};
t.id="sample";
t.environments={"线上":{},"本地":{}};
t.trialEvidence=["已留现场截图","暂无现场截图"];
t.trialHistory={"本地 · 文件":{status:"已修复"}};
assert.equal(formalRows(t).length,1);
assert.equal(proofItems(t)[0].images,0);
assert.equal(trialState(t,"本地 · 文件","失败"),"已修复");
delete t.trialHistory;
const [a,b]=proofItems(t);
assert.equal(verdict(t,a).code,4);
t.trials[1][1]="部分通过";
t.trialEvidence[1]="实机取证中，尚未完成";
const retry=verdict(t,proofItems(t)[0]);
assert.equal(retry.code,1);
assert.match(retry.line,/实机取证中/);
t.trials[1][1]="通过";
assert.equal(verdict(t,proofItems(t)[0]).code,3);
t.trials[1][1]="未验证";
selectedEnv.set(t.id,"本地");
assert.equal(verdict(t,a).code,1);
assert.equal(verdict(t,a).checked,false);
a.runs[0].state="通过";
assert.equal(verdict(t,a).code,0);
assert.equal(verdict(t,a).other.length,1);
a.runs[0].status="截图缺失或已损坏";
assert.equal(verdict(t,a).code,3);
a.runs[0].state="失败";
assert.equal(verdict(t,a).code,2);
assert.equal(verdict(t,b).code,4);
assert.equal(a.runs.length,2);
assert.equal(a.images,1);
assert.equal(a.other[0].run,"old");
assert.equal(b.notes[0][2],"传输测试");
const esc=String,btn=String;
selectedEnv.clear();
assert.equal(currentEnv(t),"线上");
t.trialEnvironments={"本地 · 文件":"联调","线上 · 导出":"隔离"};
t.environments={"联调":{total:1,failed:1},"隔离":{total:1,unverified:1}};
assert.deepEqual(environmentOptions(t),["全部环境","联调","隔离"]);
t.trialRefs={"1":["第一行的核对记录"],"2":["第二行的核对记录"]};
assert.deepEqual(proofItems(t)[0].runs.map(r=>r.refs),[["第一行的核对记录"],["第二行的核对记录"]]);
delete t.trialRefs;
assert.equal(verdict(t,a).code,2);
assert.equal(verdict(t,a).rows.length,2);
assert.match(resultChart(t,[a,b]),/0\/2<\/b>实测通过/);
selectedEnv.set(t.id,"隔离");
assert.equal(verdict(t,a).code,4);
assert.equal(verdict(t,b).code,6);
assert.match(resultChart(t,[a,b]),/0\/1<\/b>实测通过/);
assert.equal(verdict(t,a).other[0].shots[0].run,"new");
selectedEnv.set(t.id,"联调");
assert.equal(verdict(t,a).code,2);
assert.equal(verdict(t,a).rows[0].name,"本地 · 文件");
t.cards.acceptance1=["导出 · 另一个条件"];
assert.equal(proofItems(t)[0].runs.length,1);
t.checks[1][1]="下载";
assert.equal(proofItems(t)[0].images,0);
""",text=True,check=True)

    @unittest.skipUnless(shutil.which("node"), "可选的看板脚本回归需要 Node")
    def test_overview_focus_follows_records_without_changing_acceptance(self):
        html = Path(maintenance.__file__).with_name("board.html").read_text()
        start = html.index("function ownerFocus(")
        source = html[start:html.index("function trialPanel(", start)]
        subprocess.run(["node", "-"], input=source + r"""
const assert = require("node:assert/strict");
const task = {state:"待确认", checks:[[true,"检查结果"]], phases:[["准备","未开始"]]};
const expect = focus => {
  const original = JSON.stringify(task);
  assert.equal(ownerFocus(task),focus);
  assert.equal(JSON.stringify(task), original);
};
expect("需求确认");
task.state="待开发";
expect("开发准备");
task.state="进行中";
task.decisions=[{key:"D01"}];
expect("开发实施");
task.phases[0][1]="已完成";
expect("实机验收");
task.trials=[["演示环境","通过"]];
task.finish={ready:false};
task.state="待验收";
expect("实机验收");
task.finish.ready=true;
expect("业务验收");
task.state="阻塞";
expect("阻塞");
task.state="已完成";
expect("交付记录");
task.state="进行中";
task.bin="trash";
expect("交付记录");
assert.equal(ownerFocus({state:"待复验"}),"实机验收");
assert.equal(ownerFocus({state:"待验收"}),"业务验收");
assert.equal(ownerFocus({state:"暂停"}),"暂停");
""", text=True, check=True)

    @unittest.skipUnless(shutil.which("node"), "可选的看板脚本回归需要 Node")
    def test_manager_stage_navigation_survives_live_updates(self):
        html = Path(maintenance.__file__).with_name("board.html").read_text().split("<!-- delivery-manager -->")[-1]
        def section(start, end):
            return html[html.index(start):html.index(end, html.index(start))]

        source = section("function showModel(", "async function save(")
        source += section("const stageNames =", "function priorities(")
        source += section("function detail(", "function built(")
        subprocess.run(["node", "-"], input=r"""
const assert = require("node:assert/strict");
const location=new URL("http://localhost/#req/R01/5"), history={}, document={hidden:false}, dlg={open:false};
const $=()=>({}), pending=()=>[], formalRows=t=>t.trials, built=()=>false;
const canReview=()=>false, ownerFocus=()=>"开发实施";
let busy=false,d,tasks,threads,notice,interval,focus,markup,reads=0;
const note=text=>notice=text;
const setInterval=(fn,ms)=>{assert.equal(ms,4000);interval=fn};
const addEventListener=(name,fn)=>{if(name==="focus")focus=fn};
const render=()=>{markup=track(tasks[0])};
const button={closest:()=>({dataset:{task:"R01"}})};
function snapshot(revision){
  return {revision,threads:[],alerts:[],tasks:[{id:"R01",state:"进行中",checks:[],done:0,
    phases:[["核对","进行中"]],trials:revision===1?[]:[["现场","失败"]]}]};
}
let external=1;
async function api(name){
  if(name==="revision")return external;
  assert.equal(name,"model");
  reads++;
  return snapshot(external);
}
""" + source + r"""
(async()=>{
  await refresh();
  assert.equal(viewedStep(),null);
  assert.match(markup,/反馈与处理/);
  assert.doesNotMatch(markup,/实机自测|业务验收/);
  for(let i=0;i<=5;i++){
    showStep(button,i);
    assert.equal(viewedStep(),i);
    detail("R01");
    assert.equal(viewedStep(),null);
  }
  showStep(button,2);
  await interval();
  assert.equal(reads,1);
  external=2;
  dlg.open=true;
  await interval();
  assert.match(notice,/草稿/);
  assert.equal(reads,1);
  dlg.open=false;
  await focus();
  assert.equal(reads,2);
  assert.equal(viewedStep(),2);
  assert.match(markup,/aria-pressed="true" onclick="showStep\(this,2\)"/);
  assert.match(markup,/1 组失败/);
  assert.deepEqual(d,snapshot(2));
  detail("R01",0);
  assert.equal(viewedStep(),null);
})().catch(e=>{console.error(e);process.exitCode=1});
""", text=True, check=True)

    def test_choice_options_follow_decisions_without_auto_approval(self):
        self.bind()
        self.edit("update",phases=[["试行","未开始",""]],supplement=(
            "### 决策 D01 · 是否公开？\n建议：保守使用\n影响：范围有限\n推荐决定：仅本人\n其他选择：团队可见 ｜ 须核对范围\n"
            "阶段条件：试行 ｜ D01 ｜ 梳理样本 ｜ 获得确认"))
        read=lambda:maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        before=model(self.root)["tasks"][0]
        self.assertEqual(len(before["decisions"][0]["options"]),2)
        self.assertEqual([x["recommended"] for x in read()["decisions"][0]["options"]],[True,False])
        self.assertEqual(read()["decisions"][0]["options"][1]["text"],"团队可见")
        self.assertEqual(["D01"],read()["dependencies"][0]["pending"])
        self.edit("note",key="D01",answer="先做调研")
        self.assertEqual(["D01"],read()["dependencies"][0]["pending"])
        self.edit("decide",key="D01",answer="仅本人")
        self.assertEqual([],read()["dependencies"][0]["pending"])
        self.assertEqual("仅本人",read()["decisions"][0]["answer"])
        self.edit("reopen",key="D01")
        self.assertEqual(["D01"],read()["dependencies"][0]["pending"])
        after=model(self.root)["tasks"][0]
        for k in ("checks","steps","state","phases"):
            self.assertEqual(before[k],after[k])
        self.assertEqual(before["decisions"][0]["options"],after["decisions"][0]["options"])
        self.assertIn("先做调研",after["history"])
        self.assertIn("原决定 仅本人",after["history"])

    def test_old_advice_is_not_a_complete_choice(self):
        original="### 决策 D05 · 如何处理？\n建议：尚需调研\n影响：待定"
        self.assertEqual(maintenance.decision_items(original)[0]["options"],[])
        for line in ("其他选择：备选 ｜ 影响","推荐决定：无\n推荐决定：无","推荐决定：无\n其他选择：未给影响"):
            with self.assertRaises(ValueError):
                maintenance.decision_items(original+"\n"+line)
        self.bind()
        with self.assertRaisesRegex(ValueError,"关联决策"):
            self.edit("update",supplement=original+"\n阶段条件：阶段 ｜ D01 ｜ 样本 ｜ 前提")
        self.assertFalse(model(self.root)["tasks"][0]["decisions"])

    def test_decision_and_progress_are_one_update(self):
        self.bind()
        self.edit("update", supplement="### 决策 D01 · 范围和期限？\n建议：个人。\n影响：不共享。")
        note = dict(key="D01", action="note", answer="仅本人，期限未定")
        self.edit("update", decisions=[note], next="确认期限")
        self.assertTrue(self.edit("update", decisions=[note])["unchanged"])
        before = maintenance.managed_revision(flow, self.root)
        decision = dict(note, action="decide", answer="仅本人，保留一天")
        for bad in ([decision, note], [dict(note, action="reopen")],
                    [decision, dict(note, key="D99")], [dict(note, answer="多\n行")]):
            with self.assertRaises(ValueError):
                self.edit("update", decisions=bad, next="不应写入")
            self.assertEqual(maintenance.managed_revision(flow, self.root), before)
        self.edit("update", decisions=[decision], next="复核隔离",
                  groups=[dict(index=0, steps=[[True,"保留一天","期限测试通过"]])])
        delta = maintenance.editor_view(flow,self.root)["tasks"][0]["checkDelta"]
        self.assertEqual(delta[0]["after"][0][1],"保留一天")
        self.assertTrue(self.edit("update", decisions=[decision])["unchanged"])
        current = maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(current["pending"],0)
        self.assertIn("负责人决定：仅本人，保留一天",current["spec"])
        self.assertEqual(current["next"],"复核隔离")
        self.assertEqual(current["checks"],[[True,"本机"],[False,"实机"]])
        self.assertEqual(self.check.read_text().count("期限未定"),1)
        with self.assertRaises(ValueError):
            self.edit("update", decisions=[note])

    def test_spec_supplement_and_decision_lifecycle(self):
        self.bind()
        before = self.check.read_bytes()
        supplement = "### 决策 D01 · 是否允许？\n建议：仅本人。\n影响：需要重新授权。"
        self.edit("update",supplement=supplement)
        self.assertTrue(self.edit("update",supplement=supplement)["unchanged"])
        self.assertEqual(self.check.read_bytes(),before)
        def current():
            return maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(current()["pending"],1)
        self.assertIn("目标",current()["spec"])
        for bad in ("负责人决定：是",supplement.replace("仅本人","任意人"),"### 决策 D02 · 测试"):
            with self.assertRaises(ValueError):
                self.edit("update",supplement=bad)
        self.edit("note",key="D01",answer="范围待定")
        self.assertEqual(current()["pending"],1)
        self.assertIn("阶段意见：范围待定",current()["spec"])
        self.edit("decide",key="D01",answer="仅限当前项目")
        self.assertNotIn("阶段意见：",current()["spec"])
        self.assertIn("范围待定",self.check.read_text())
        with self.assertRaises(ValueError):
            self.edit("note",key="D01",answer="覆盖决定")
        self.assertEqual(current()["pending"],0)
        self.assertIn("负责人决定：仅限当前项目",current()["spec"])
        with self.assertRaises(ValueError):
            self.edit("decide",key="D01",answer="替换")
        with self.assertRaises(ValueError):
            self.edit("edit",title="示例",state="进行中",next="核对",spec="移除决定")
        self.edit("reopen",key="D01")
        self.assertEqual(current()["pending"],1)
        self.assertNotIn("负责人决定：",current()["spec"])
        self.assertIn("原决定 仅限当前项目",self.check.read_text())
        self.assertEqual(current()["checks"],[[True,"本机"],[False,"实机"]])
        self.assertEqual(current()["state"],"待复验")

    def test_refresh_legacy_without_regrading(self):
        self.bind()
        before = self.check.read_text()
        labels = [dict(index=0,goal="本机可查"),dict(index=1,goal="线上可查")]
        self.edit("update",goals=labels)
        self.assertEqual(self.check.read_text(),before.replace("本机","本机 ｜用户目标：本机可查").replace("实机","实机 ｜用户目标：线上可查"))
        self.assertTrue(self.edit("update",goals=labels)["unchanged"])
        labels[0]["goal"] = "离线可查"
        self.edit("update",goals=labels[:1],risk="等待复核")
        self.assertIn("- [x] 本机 ｜用户目标：离线可查",self.check.read_text())
        self.assertIn("- [ ] 实机 ｜用户目标：线上可查",self.check.read_text())
        saved = self.check.read_bytes()
        for bad in (labels*2, [dict(index=2,goal="超界")], [dict(index=1,goal="改\n- [x] 原文")],
                    [dict(index=0,goal="替换",checked=False)], [dict(index=0,goal="")]):
            with self.assertRaises(ValueError):
                self.edit("update",goals=bad)
            self.assertEqual(saved,self.check.read_bytes())

    def test_owner_notes_and_acceptance_are_independent(self):
        self.bind()
        original = maintenance.next_turn(flow, self.root)["fingerprint"]
        self.edit("update", outcome="两次样本正确", risk="未验跨月")
        data = maintenance.next_turn(flow, self.root, "R01")["active"]["R01"]
        self.assertEqual(data["owner"], {"outcome":"两次样本正确","risk":"未验跨月"})
        self.assertNotEqual(original, maintenance.next_turn(flow, self.root)["fingerprint"])
        self.assertTrue(self.edit("update",risk="未验跨月")["unchanged"])
        self.edit("update",groups=[dict(index=0,steps=[[True,"抽查","样本 A"]])])
        self.edit("replace",index=0,text="本机 ｜用户目标：离线查看结果")
        task = model(self.root)["tasks"][0]
        self.assertTrue(task["checks"][0][0] and task["steps"][0][0][0])
        self.edit("replace",index=0,text="其他环境 ｜用户目标：离线查看结果")
        task = model(self.root)["tasks"][0]
        self.assertFalse(task["checks"][0][0] or task["steps"][0][0][0])
        self.assertEqual(task["owner"],data["owner"])
        with self.assertRaises(ValueError):
            self.edit("update",risk="风险\n状态：已完成")

    def test_update_topics_resolve_only_declared_paths(self):
        skill=maintenance.skill_templates()["delivery-update"]
        topics=maintenance.update_topics()
        self.assertTrue(topics)
        for name in topics:
            self.assertIn("`"+name+"`",skill)
            self.assertTrue(maintenance.template(flow,[name])["guide"])
        with self.assertRaises(ValueError):
            maintenance.template(flow,["update/../../other"])

    def test_compact_steps_keep_evidence_and_reject_reordered_scope(self):
        self.bind()
        self.edit("update",groups=[dict(index=1,steps=[[True,"执行","证据一"],[False,"补验","旧失败"]])])
        original=maintenance.personal_text(self.check)
        self.edit("update",inline=False)
        compact=self.check.read_text()
        self.assertIn("delivery update R01 --item N",compact)
        self.assertIn("  - [x] 执行",compact)
        self.assertNotIn("证据一",compact)
        self.assertEqual(maintenance.personal_text(self.check),original)
        self.check.write_text(compact.replace("执行","其他动作"))
        with self.assertRaisesRegex(ValueError,"开发依据"):
            maintenance.personal_text(self.check)
        self.check.write_text(compact)
        self.edit("update",next="继续")
        self.assertEqual(model(self.root)["tasks"][0]["steps"][1][1][2],"旧失败")
        self.edit("update",inline=True)
        self.assertIn(" ｜依据：证据一",self.check.read_text())

    def test_new_checklist_keeps_machine_fields_out_of_default_read(self):
        self.bind()
        self.edit("create",title="新目标",state="待确认",check="可查看",spec="交付目标：查结果",next="确认")
        check=self.check.parent.parent/"R02/CHECKLIST.md"
        self.assertIn("delivery update R02 --item N",check.read_text())
        self.assertTrue(maintenance.record_path(check).is_file())
        self.assertIn("尚无验收证据",maintenance.personal_text(check))

    def test_active_layout_archive_restore_and_recovery(self):
        from unittest.mock import patch
        import organize
        self.bind()
        docs=self.index.parent
        self.edit("update",next="接续")
        old=self.root/"backup"
        docs.rename(old)
        organize.prepare(old,docs)
        self.edit("update",next="保留进展")
        folder=docs/"requirements/R01"
        self.assertEqual({p.name for p in folder.iterdir()},
                         {"START.md","OPEN.md","SPEC.md","verification.json"})
        self.assertFalse((docs/"current").exists())
        self.assertIn("保留进展",(folder/"START.md").read_text())
        (folder/"附件.txt").write_text("保留")
        original=Path.unlink
        def stop(path,*args,**kw):
            if path.name=="manage.pending.json":
                raise KeyboardInterrupt
            return original(path,*args,**kw)
        with patch.object(Path,"unlink",stop), self.assertRaises(KeyboardInterrupt):
            self.edit("archive",reason="暂停")
        self.assertFalse(folder.exists())
        maintenance.recover_edit(flow,self.root)
        self.assertTrue((folder/"START.md").is_file())
        self.edit("archive",reason="暂停")
        self.assertFalse(folder.exists())
        self.assertEqual((docs/"history/R01/附件.txt").read_text(),"保留")
        self.assertTrue((docs/"history/R01/CHECKLIST.md").is_file())
        self.assertFalse(maintenance.requirements(docs,active_only=True))
        self.assertTrue(flow.local(self.root,".delivery/requirements/R01/SPEC.md").exists())
        self.edit("restore")
        self.assertIn("保留进展",(folder/"START.md").read_text())
        self.assertEqual((folder/"附件.txt").read_text(),"保留")
        self.edit("create",title="另一项",state="进行中",next="核实",spec="新需求",check="新标准")
        self.assertTrue((folder.parent/"R02/START.md").exists())
        self.assertFalse((folder.parent/"R02/CHECKLIST.md").exists())
        self.assertIn("requirements/R02/START.md",self.index.read_text())

    def test_generated_reading_preserves_originals(self):
        self.bind()
        self.edit("update", next="检查现场")
        current = self.index.parent / "current/R01"
        start = current / "START.md"
        history = self.index.parent / "history/R01/snapshot.json"
        self.assertIn("检查现场", start.read_text())
        self.assertIn("实机", (current/"OPEN.md").read_text())
        self.assertEqual(flow.read(history)["checks"], flow.read(current/"verification.json")["checks"])
        original = self.check.read_bytes()
        self.edit("archive", reason="暂停跟进")
        self.assertFalse(current.exists())
        self.assertTrue(history.exists())
        self.edit("restore")
        self.assertEqual(self.check.read_bytes(), original)
        start.write_text("独立修改")
        with self.assertRaisesRegex(ValueError, "独立改动"):
            self.edit("update", next="不能覆盖")
        self.assertEqual(start.read_text(), "独立修改")
        self.assertEqual(self.check.read_bytes(), original)

    def test_spec_guide_and_read_only_excerpt(self):
        self.bind()
        path = self.check.with_name("SPEC.md")
        original = "# 示例\n先前约定以此为准\n## 约束\n~~~\n## 代码\n~~~\n### 约束\n原文\nhttps://example.invalid\n"
        path.write_text(original)
        def cli(*args):
            return subprocess.run([sys.executable, "-IB", flow.__file__, *args],
                                  cwd=self.root, capture_output=True, text=True)
        brief = json.loads(cli("next","--id","R01","--brief").stdout)["active"]["R01"]
        guide = brief["specGuide"]
        self.assertEqual(guide["章节起行"], [[3,"约束"],[7,"约束"]])
        self.assertEqual(guide["开头摘录"],"先前约定以此为准")
        self.assertNotIn("原文\nhttps", str(brief))
        result = json.loads(cli("update","R01","--spec-lines","7:9").stdout)
        self.assertEqual(result["text"], "### 约束\n原文\n敏感内容已省略")
        for span in ("0:1","3:2","2:10","1",""):
            self.assertNotEqual(cli("update","R01","--spec-lines",span).returncode,0)
        self.assertNotEqual(cli("update","R01","--spec-lines","1:2","--apply").returncode,0)
        self.assertEqual(path.read_text(), original)
        self.assertEqual(maintenance.spec_guide("# 示例\n"+"## 标题\n"*20,"R01")["未列章节数"],4)

    def test_focus_and_storage_roundtrip(self):
        from unittest.mock import patch
        self.bind()
        self.check.write_text(self.check.read_text()+"历史证据甲\n"*4000)
        self.edit("update",trials=[["A · 实机","未验证","等待",""],["B · 本机","未验证","其他组",""]],
                  cards=[["trial",i,"版","执行","预期"] for i in range(2)])
        def cli(*args):
            return json.loads(subprocess.check_output(
                [sys.executable,"-IB",flow.__file__,"update","R01",*args],cwd=self.root,text=True))
        self.assertNotIn("历史证据甲",self.check.read_text())
        self.assertEqual(cli("--history")["history"].count("历史证据甲"),4000)
        summary=cli()
        self.assertNotIn("spec",summary)
        self.assertNotIn("steps",summary)
        self.assertEqual(list(cli("--item","2")["groups"]),["1"])
        self.assertNotIn("其他组",str(cli("--trial","1")))
        self.assertEqual(len(cli("--full")["trials"]),2)
        with self.assertRaises(ValueError):
            self.edit("update",trialPatch=[[1,"未验证","改",""],[1,"未验证","改二",""]])
        self.edit("update",trialPatch=[[1,"未验证","新计划",""]],cards=[["trial",0,"版","执行","预期"]])
        self.assertEqual(cli("--full")["trials"][1][2],"其他组")
        data=maintenance.record_path(self.check)
        raw=data.read_bytes()
        rev=maintenance.managed_revision(flow,self.root,"R01")
        data.write_bytes(raw+b" ")
        self.assertNotEqual(rev,maintenance.managed_revision(flow,self.root,"R01"))
        with self.assertRaises(ValueError):
            model(self.root)
        data.write_bytes(raw)
        before=maintenance.personal_text(self.check)
        original=flow.atomic
        def fail(path,body):
            if path==data and body!=raw.decode():
                raise OSError("模拟写入中断")
            return original(path,body)
        with patch.object(flow,"atomic",fail),self.assertRaises(OSError):
            self.edit("update",trialPatch=[[1,"未验证","中断",""]],cards=[["trial",0,"版","执行","预期"]])
        self.assertEqual(maintenance.personal_text(self.check),before)
        self.edit("update",inline=True)
        self.assertEqual(self.check.read_text(),before)
        self.edit("update",inline=False)
        self.assertNotIn("历史证据甲",self.check.read_text())
        self.assertEqual(maintenance.personal_text(self.check),before)
        self.assertEqual(cli("--history")["history"].count("历史证据甲"),4000)

    def test_feedback_with_development_uses_full_current_message(self):
        import os, uuid
        from unittest.mock import patch
        self.bind()
        thread=str(uuid.uuid4())
        folder=self.root/"sessions/2026/01/01"
        folder.mkdir(parents=True)
        log=folder/("rollout-test-"+thread+".jsonl")
        def send(text,role="user"):
            with log.open("a") as file:
                print(json.dumps(dict(timestamp="now",type="response_item",payload=dict(
                    type="message",role=role,content=[dict(type="input_text",text=text)]))),file=file)
        with patch.dict(os.environ,CODEX_HOME=str(self.root),CODEX_THREAD_ID=thread):
            msg="继续做。第一页单位错误，请修复并验证。"
            send(msg)
            issue=dict(item=1,quote="第一页单位错误")
            with self.assertRaises(ValueError):
                maintenance.decision_source(flow,self.root/".delivery","R01",thread,issue["quote"])
            self.edit("update",issue=issue,implementation="修复单位",validation="本机通过")
            task=model(self.root)["tasks"][0]
            self.assertFalse(task["checks"][0][0])
            self.assertEqual(task["feedback"][0]["message"],msg)
            self.assertEqual(task["owner"]["validation"],"本机通过")
            for filename in ["START.md","OPEN.md"]:
                self.assertIn(msg,(self.index.parent/"current/R01"/filename).read_text())
            self.assertTrue(self.edit("update",issue=issue)["unchanged"])
            before=self.check.read_bytes()
            send("只读，不操作。")
            send(msg,"assistant")
            for text in [None,"第一页单位错误，第一页单位错误", "<send_user_message_question_reply>第一页单位错误</send_user_message_question_reply>",
                         "第一页单位错误"+chr(10)+"其他内容","第一页单位错误"+"甲"*1201]:
                if text:
                    send(text)
                with self.assertRaises(ValueError):
                    self.edit("update",issue=issue,validation="错误覆盖")
                self.assertEqual(before,self.check.read_bytes())
            send("继续做。第二页显示空白，请核对")
            with self.assertRaises(ValueError):
                self.edit("update",issue=dict(item=2,quote="第二页显示空白"),groups=[{}])
            self.assertEqual(before,self.check.read_bytes())

    def test_session_issue_requires_quote_and_survives_other_changes(self):
        from unittest.mock import patch
        self.bind()
        spec=self.check.with_name("SPEC.md")
        spec.write_text(spec.read_text()+"\n明确排除：不修改权限\n")
        issue=dict(item=1,quote="第一页单位错误")
        with self.assertRaises(ValueError):
            self.edit("update",issue=issue)
        with patch.object(maintenance,"decision_source",side_effect=lambda *a, **kw: a[4] if kw.get("feedback") else "2026-01-01"):
            self.edit("update",issue=issue)
            self.assertTrue(self.edit("update",issue=issue)["unchanged"])
            self.edit("update",issue=dict(item=1,quote="第二页空白"))
        with self.assertRaises(ValueError):
            self.edit("update",risk="新的独立风险")
        self.edit("update",risk="新的独立风险",scopeReview="不涉及权限")
        task=model(self.root)["tasks"][0]
        self.assertFalse(task["checks"][0][0])
        self.assertEqual(task["feedback"][0]["message"],"第一页单位错误\n第二页空白")
        brief=maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(task["feedback"],brief["feedback"])
        self.edit("update",inline=False)
        self.assertNotIn("验收反馈：",self.check.read_text())
        self.assertEqual(task["feedback"],model(self.root)["tasks"][0]["feedback"])
        self.assertTrue(self.edit("update",inline=False)["unchanged"])

    def test_sparse_progress_roundtrip_and_scoped_history(self):
        self.bind()
        self.edit("update", groups=[dict(index=1,steps=[
            [False,"单页",""],[False,"多页",""],[False,"并发",""]])])
        def cli(*args, **data):
            return json.loads(subprocess.check_output(
                [sys.executable, "-IB", flow.__file__, "update", "R01", *args],
                cwd=self.root, text=True, input=json.dumps(data)))
        before = cli("--full")
        first = cli("--apply", revision=before["revision"], progress=[
            [2,1,True,"单页通过"],[2,2,False,"样本甲漏行，见首次报告"]])
        self.assertEqual(first["readback"]["verifiedSteps"],["2.1","2.2"])
        self.assertEqual(cli("--brief")["openSteps"], dict(withEvidence=1,withoutEvidence=1))
        fix = [[2,2,False,"修正页码后甲通过，仍缺乙"]]
        second = cli("--apply", revision=first["revision"], progress=fix, validation="定向复验")
        self.assertEqual(second["readback"]["verified"],["validation"])
        self.assertTrue(cli("--apply",revision=second["revision"], progress=fix)["unchanged"])
        after = cli("--full")
        self.assertEqual(before["checks"],after["checks"])
        self.assertEqual(after["development"],dict(done=1,total=3))
        self.assertEqual(after["steps"][1][::2],[[True,"单页","单页通过"],[False,"并发",""]])
        self.assertNotIn("甲漏行",str(after))
        trace = cli("--step","2.2")
        self.assertEqual(trace["current"],after["steps"][1][1])
        self.assertEqual([h["proof"] for h in trace["history"]],["样本甲漏行，见首次报告"])
        self.assertNotIn("单页通过",str(trace))
        self.edit("update",progress=[[2,2,True,"甲乙通过"]])
        self.edit("update",progress=[[2,2,False,"丙失败，待复查"]])
        self.assertEqual([h["done"] for h in cli("--step","2.2")["history"]],[True,False,False])
        self.edit("update",groups=[dict(index=1,steps=[[False,"新标准","新依据"]])])
        self.assertEqual(cli("--step","2.1")["history"],[])

    def test_sparse_progress_invalid_batch_is_atomic(self):
        self.bind()
        self.edit("update",groups=[dict(index=1,steps=[[False,"抽样","原依据"]])])
        valid = [2,1,False,"新依据"]
        revision = maintenance.managed_revision(flow,self.root)
        for batch in [None, [], [valid,valid], [valid,[2,2,True,"错位"]], [[1,1,False,"越界"]],
                      [[2,0,False,"越界"]], [[2,True,False,"错序"]], [[2,1,1,"错型"]],
                      [[2,1,False,""]], [[2,1,True,""]], [[2,1,False,"内容\n换行"]]]:
            with self.assertRaises(ValueError):
                self.edit("update",progress=batch,next="不得生效")
        for extra in [dict(groups=[]),dict(reframe={})]:
            with self.assertRaises(ValueError):
                self.edit("update",progress=[valid],**extra)
        self.assertEqual(revision,maintenance.managed_revision(flow,self.root))
        self.edit("update",next="并发变更")
        with self.assertRaises(ValueError):
            maintenance.edit_requirement(flow,self.root,dict(op="update",id="R01",revision=revision,progress=[valid]))
        self.assertIn("原依据",self.check.read_text())

    def test_steps_flow_without_acceptance_changes(self):
        self.bind()
        before = model(self.root)["tasks"][0]
        rows = [[True,"用例","本地断言通过"],[False,"联调",""]]
        groups = [dict(index=1, steps=rows)]
        self.edit("update", groups=groups)
        task = model(self.root)["tasks"][0]
        self.assertEqual(task["checks"],before["checks"])
        self.assertEqual(task["development"],{"done":1,"total":2})
        self.assertEqual(task["steps"],[[],rows])
        self.assertTrue(self.edit("update",groups=groups)["unchanged"])
        self.edit("toggle",index=0,checked=False)
        self.edit("remove",index=1)
        self.assertNotIn("用例",str(maintenance.next_turn(flow,self.root,"R01")))
        self.edit("recover",index=0)
        self.assertEqual(model(self.root)["tasks"][0]["steps"],[[],rows])
        self.edit("replace",index=1,text="改后")
        self.assertEqual(model(self.root)["tasks"][0]["development"]["done"],0)
        self.edit("update",groups=[dict(index=1,steps=[])])
        self.assertIn("本地断言通过",self.check.read_text())
        self.assertNotIn("本地断言通过",str(maintenance.next_turn(flow,self.root,"R01")))

    def test_step_correction_can_reuse_verified_proof(self):
        self.bind()
        def change(title, proof):
            self.edit("update",groups=[dict(index=0,steps=[[True,title,proof]])])
        change("验证反回", "导航用例通过")
        change("验证返回", "导航用例通过")
        with self.assertRaises(ValueError):
            change("验证返回", "")
        task=model(self.root)["tasks"][0]
        self.assertIn("验证反回",task["history"])
        self.assertEqual(task["steps"][0],[[True,"验证返回","导航用例通过"]])

    def test_update_preserves_legacy_spacing(self):
        self.bind()
        line = "- [X]  本机"
        self.check.write_text(self.check.read_text().replace("- [x] 本机",line))
        original = self.check.read_bytes()
        self.assertEqual(maintenance.next_turn(flow,self.root)["active"]["R01"]["done"],1)
        self.edit("update", groups=[dict(index=0, steps=[[False,"核查",""]])])
        self.assertEqual(self.check.read_bytes().replace("  - [ ] 核查\n".encode(),b""),original)
        self.assertEqual(model(self.root)["tasks"][0]["checks"][0],[True," 本机"])

    def test_steps_fail_closed(self):
        self.bind()
        old = self.check.read_text()
        for row in [[True,"完成",""],[1,"完成","文本"],[False,"多行\n越界",""],
                    [True,"测试","https://example.invalid"],[False,"隐藏 ｜依据：错",""]]:
            with self.assertRaises(ValueError):
                self.edit("update",groups=[dict(index=1,steps=[row])])
        with self.assertRaises(ValueError):
            self.edit("update",next="计划",checks=[])
        self.assertEqual(old,self.check.read_text())
        for text in ("  - [ ] 无父项\n", "- [ ] 一级\n    - [ ] 越级\n",
                     "- [ ] 一级\n  - [x] 无证据\n"):
            self.check.write_text(old.replace("- [x] 本机",text))
            with self.assertRaises(ValueError):
                model(self.root)

    def test_shared_config_and_concurrent_worktrees(self):
        import os, uuid
        from concurrent.futures import ThreadPoolExecutor
        self.bind()
        team = self.root / flow.CONFIG
        team.rename(self.root / flow.LOCAL_CONFIG)
        team.write_text('{"framework":"Delivery Foundry","project":"shared"}')
        def git(*args):
            subprocess.run(["git", "-c", "user.name=Example", "-c", "user.email=example@example.invalid",
                            *args], cwd=self.root, check=True, capture_output=True)
        git("add", "-f", flow.CONFIG)
        git("commit", "-qm", "team configuration")
        shared = team.read_bytes()
        trees = [self.root / "a", self.root / "b"]
        for tree in trees:
            git("worktree", "add", "-q", "--detach", str(tree))
        other = self.check.parent.with_name("R02")
        shutil.copytree(self.check.parent, other)
        self.index.write_text(self.index.read_text() + self.index.read_text().replace("R01", "R02"))
        threads = {tree:str(uuid.uuid4()) for tree in trees}
        def cli(tree, *args, data=None, ok=True):
            p = subprocess.run([sys.executable, "-IB", flow.__file__, *args], cwd=tree,
                               input=json.dumps(data), capture_output=True, text=True,
                               env=dict(os.environ, CODEX_THREAD_ID=threads[tree]))
            self.assertEqual(p.returncode == 0, ok, p.stderr)
            return json.loads(p.stdout) if ok else p.stderr
        def update(tree, rid, rev, text, ok=True):
            return cli(tree, "update", rid, "--apply", data=dict(revision=rev, next=text), ok=ok)
        a,b = trees
        with ThreadPoolExecutor(2) as pool:
            links = list(pool.map(lambda t: cli(t,"next","--id","R01","--resume"), trees))
            self.assertTrue(all(r["linked"] for r in links))
            self.assertEqual({r["id"] for r in flow.read(flow.state(self.root)/"threads.json")}, set(threads.values()))
            rev = cli(a, "update", "R01", "--brief")["revision"]
            rev2 = cli(b, "update", "R02", "--brief")["revision"]
            writes = [pool.submit(update,a,"R01",rev,"第一项"),pool.submit(update,b,"R02",rev2,"第二项")]
            for write in writes:
                write.result()
        self.assertIn("第一项", self.check.read_text())
        for rid, label in [("R01","第一项"),("R02","第二项")]:
            view = Path(".delivery/current")/rid/"START.md"
            self.assertIn(label, (self.root/view).read_text())
            self.assertFalse(any((tree/view).exists() for tree in trees))
        self.assertIn("第二项", (other/"CHECKLIST.md").read_text())
        self.assertIn("本需求", update(b,"R01",rev,"覆盖",False))
        self.assertIn("本需求", update(b,"R01",rev2,"跨项",False))
        self.edit("update", trials=[["[非页面] 文件","未验证","准备",""]],
                  cards=[["trial",0,"甲","核对","一致"]])
        (self.root/"proof").write_text("main")
        (a/"proof").write_text("tree")
        cli(a, "trial","R01","2","1","file","proof")
        run = flow.read(flow.state(self.root)/"trial-runs.json")["R01"][-1]
        self.assertEqual(run["checkout"]["tree"], flow.data_key(a))
        self.assertEqual(run["checkout"]["head"], flow.git(a,"rev-parse","HEAD"))
        (a/"proof").unlink()
        self.assertEqual((self.root/run["file"]).read_text(), "tree")
        self.assertEqual(team.read_bytes(), shared)
        self.assertFalse((a/".delivery/state").exists())
        git("rm","-q",flow.CONFIG)
        self.assertIn("R01", cli(b,"next","--id","R01","--brief")["active"])
        git("restore","--staged","--worktree",flow.CONFIG)
        git("add","-f",flow.LOCAL_CONFIG)
        self.assertIn("已被 Git 跟踪",cli(a,"update","R01",ok=False))

    def test_resume_only_links_explicit_active_current_session(self):
        import os, uuid
        self.bind()
        tid = str(uuid.uuid4())
        def run(*args,thread=tid):
            return json.loads(subprocess.check_output(
                [sys.executable,"-IB",flow.__file__,"next","--id","R01",*args],
                cwd=self.root,env=dict(os.environ,CODEX_THREAD_ID=thread,CODEX_SESSION_ID=""),text=True))
        path = flow.state(self.root)/"threads.json"
        orig = self.check.read_bytes()
        self.assertIn("spec",run("--full")["active"]["R01"])
        self.assertNotIn("spec",run()["active"]["R01"])
        self.assertNotIn("spec",run("--brief")["active"]["R01"])
        self.assertFalse(run("--resume",thread="")["linked"])
        self.assertFalse(path.exists())
        result = run("--resume")
        self.assertTrue(result["linked"] and result["added"])
        self.assertNotIn(tid,str(result))
        stamp = path.stat().st_mtime_ns
        self.assertFalse(run("--resume")["added"])
        self.assertEqual(path.stat().st_mtime_ns,stamp)
        self.assertTrue(run("--resume",thread=str(uuid.uuid4()))["added"])
        self.assertEqual(len(model(self.root)["threads"]),2)
        self.assertEqual(self.check.read_bytes(),orig)
        self.edit("archive",reason="暂停")
        self.assertFalse(run("--resume",thread=str(uuid.uuid4()))["linked"])
        self.assertEqual(len(model(self.root)["threads"]),2)

    def test_conflicting_or_interrupted_resume_cannot_write(self):
        import os, uuid
        self.bind()
        path = flow.state(self.root)/"threads.json"
        def attempt(*flags):
            result = subprocess.run([sys.executable,"-IB",flow.__file__,"next","--id","R01",*flags],
                cwd=self.root,env=dict(os.environ,CODEX_THREAD_ID=str(uuid.uuid4())),
                capture_output=True,text=True)
            self.assertNotEqual(result.returncode,0)
            self.assertFalse(path.exists())
            return result.stderr + result.stdout
        for flags in [("--brief","--resume"),("--resume","--brief")]:
            self.assertIn("--brief",attempt(*flags))
        journal=path.with_name("manage.pending.json")
        journal.write_text("{}")
        for flag in ("--brief","--resume"):
            self.assertIn("保存中断",attempt(flag))
        self.assertEqual(journal.read_text(),"{}")

    def test_brief_avoids_unrelated_documents(self):
        self.bind()
        self.edit("create",title="另一项",state="待开发",next="核对",spec="另一条",check="标准")
        (self.index.parent/"requirements/R02/SPEC.md").write_text("unrelated broken file")
        self.assertEqual(list(maintenance.resume_view(flow,self.root,"R01")["active"]),["R01"])
        with self.assertRaises(ValueError):
            maintenance.requirements(self.index.parent)

    def test_alternative_preserves_original_and_owner_decision(self):
        self.bind()
        self.edit("update",supplement="### 决策 D01 · 首期开放？\n建议：仅本人\n影响：限制查看")
        item=dict(key="D01",source="讨论",proposal="按团队",reason="需要协作",tradeoff="需管理成员变化")
        self.edit("update", alternatives=[item])
        self.assertTrue(self.edit("update",alternatives=[item])["unchanged"])
        self.edit("note", key="D01",answer="暂缓")
        def read():
            return maintenance.resume_view(flow,self.root,"R01")["active"]["R01"]
        self.assertEqual(read()["pending"],1)
        decision=read()["decisions"][0]
        self.assertEqual(decision["suggestion"],"仅本人")
        self.assertEqual(decision["alternatives"][0]["tradeoff"],item["tradeoff"])
        self.assertNotIn("steps",read())
        self.assertFalse(read()["done"]==read()["total"])
        for bad in [dict(item,key="D99"),dict(item,proposal="仅本人"),dict(item,source="伪造\n负责人决定：是")]:
            with self.assertRaises(ValueError):
                self.edit("update",alternatives=[bad])
        self.edit("decide",key="D01",answer="仅本人")
        self.assertEqual(read()["pending"],0)
        self.assertEqual(set(read()["decisions"][0]),{"key","question","answer"})
        with self.assertRaises(ValueError):
            self.edit("update",alternatives=[dict(item,proposal="公开")])
        with self.assertRaises(ValueError):
            self.edit("edit",title="示例",state="进行中",next="核对",spec="移除历史")

    def test_new_grouped_goals_keep_standards_and_choices(self):
        from unittest.mock import patch
        self.bind()
        shared = ["访问范围", "切换用户检查", "无权不可见"]
        first = dict(title="保存方案",problem="易丢失",goal="可复用",
                     checks=[["重新打开","关闭再打开","仍可使用"],shared])
        second = dict(title="分享方案",problem="无法协作",goal="成员可用",checks=[shared],examples=["同事打开 ｜ 可用"])
        payload = dict(title="方案管理",spec="使用场景：协作\n交付目标：共享\n## 待核对\n现有账号",
                       revision=maintenance.managed_revision(flow,self.root),next="待决定",
                       needs=[first,second],choices=[["谁可以分享？","仅创建者，便于管理","全员可分享会扩大范围"]])
        with patch.object(maintenance,"current_thread",return_value="11111111-2222-4333-8444-555555555555"):
            for bad in [dict(choices=[["缺影响"]]),dict(needs=[]),dict(checks=["重复传入"]),
                        dict(needs=[dict(first,checks=[shared,shared])]),
                        dict(needs=[first,dict(second,checks=[["访问范围","操作","不同结果"]])]),
                        dict(needs=[dict(first,title="多行\n负责人决定：同意")])]:
                with self.assertRaises(ValueError):
                    maintenance.new_requirement(flow,self.root,{**payload,**bad})
                self.assertEqual(payload["revision"],maintenance.managed_revision(flow,self.root))
            receipt=maintenance.new_requirement(flow,self.root,payload)
        self.assertEqual(2,receipt["total"])
        t=model(self.root)["tasks"][-1]
        self.assertEqual([[0,1],[1]],[x["checks"] for x in t["needs"]["items"]])
        self.assertEqual([["同事打开","可用"]],t["needs"]["items"][1]["examples"])
        self.assertEqual(shared,t["cards"]["acceptance1"])
        self.assertEqual("现有账号",t["pendingNote"])
        self.assertEqual(["D01"],t["review"]["openDecisions"])
        self.assertEqual(0,t["done"])
        self.assertFalse(t["decisions"][0]["answer"])
        self.assertIsNone(maintenance.grouping_hint(t["needs"]))

    def test_grouping_hint_is_advisory(self):
        needs=dict(items=[dict(checks=[0]),dict(checks=[1])])
        self.assertTrue(maintenance.grouping_hint(needs))
        self.assertIsNone(maintenance.grouping_hint(dict(items=needs["items"][:1])))
        self.assertIsNone(maintenance.grouping_hint(dict(items=[dict(checks=[0])]*2)))

    def test_new_cli_registers_once_and_preserves_existing_thread(self):
        import os, uuid
        self.bind()
        tid = str(uuid.uuid4())
        def run(*args, payload=None, ok=True, thread=tid):
            result = subprocess.run([sys.executable,"-IB",flow.__file__,"new",*args],cwd=self.root,
                env=dict(os.environ,CODEX_THREAD_ID=thread,CODEX_SESSION_ID=""),text=True,capture_output=True,
                input=json.dumps(payload) if payload is not None else None)
            self.assertEqual(result.returncode == 0,ok,result.stderr)
            return json.loads(result.stdout) if ok else result.stderr
        view = run()
        self.assertEqual(list(view["active"]),["R01"])
        self.assertFalse(run(thread="")["canLink"])
        data = dict(title="保存选项", spec="使用场景：复查\n交付目标：重新使用", next="确认范围",
                    checks=["保存成功","空名称提示"],revision=view["revision"])
        for bad in (dict(state="已完成"),dict(thread=tid),dict(checks=[]),dict(checks=["a","a"]),
                    dict(checks=["正常\n- [x] 已验"]),dict(checks=["正常", ""])):
            run("--apply",payload={**data,**bad},ok=False)
        run("--apply",payload=data,thread="",ok=False)
        self.assertEqual(run(),view)
        result = run("--apply",payload=data)
        self.assertTrue(result["linked"])
        self.assertEqual(result["id"],"R02")
        run("--apply",payload={**data,"title":"另一项"},ok=False)
        task = model(self.root)["tasks"][-1]
        self.assertEqual(task["checks"],[[False,item] for item in data["checks"]])
        self.assertEqual(task["state"],"待确认")
        self.assertNotIn(tid,str(task))
        self.assertNotIn(tid,self.index.read_text())
        first = model(self.root)["threads"][0]
        self.assertEqual(first["id"],tid)
        self.assertEqual(first["tasks"],["R02"])
        self.edit("archive",rid="R02",reason="暂停")
        preview = run()
        self.assertNotIn("保存选项",str(preview))
        data.update(revision=preview["revision"])
        run("--apply",payload=data,ok=False)
        run("--apply",payload={**data,"title":"选择格式"})
        self.assertEqual(model(self.root)["threads"],[{**first,"tasks":["R02","R03"]}])

    def test_new_rolls_back_thread_index_and_documents(self):
        import os, uuid
        from unittest.mock import patch
        self.bind()
        before = self.index.read_bytes()
        rev = maintenance.managed_revision(flow,self.root)
        data = dict(revision=rev, title="结果复查", spec="明确范围", next="核对",
                    checks=["完整结果"])
        atomic = flow.atomic
        def fail(path, text):
            if path.name == "SPEC.md":
                raise OSError("write failed")
            return atomic(path, text)
        with patch.dict(os.environ,CODEX_THREAD_ID=str(uuid.uuid4())), patch.object(flow,"atomic",fail):
            with self.assertRaises(OSError):
                maintenance.new_requirement(flow,self.root,data)
        self.assertEqual(before,self.index.read_bytes())
        self.assertFalse((self.index.parent/"state/threads.json").exists())
        self.assertFalse((self.index.parent/"requirements/R02").exists())
        self.assertEqual(rev,maintenance.managed_revision(flow,self.root))

    def test_step_cli_stale_and_thread_isolation(self):
        import os
        self.bind()
        def cli(thread,*args,data=None):
            result = subprocess.run([sys.executable,"-IB",flow.__file__,*args],cwd=self.root,
                env=dict(os.environ,CODEX_THREAD_ID=thread),text=True,capture_output=True,
                input=json.dumps(data) if data is not None else None,check=True)
            return json.loads(result.stdout)
        for thread in ["a","b"]:
            cli(thread,"check","--brief")
        snapshot = cli("a","update","R01")
        payload = dict(revision=snapshot["revision"],groups=[dict(index=0,steps=[[True,"执行","用例通过"]])])
        cli("a","update","R01","--apply",data=payload)
        with self.assertRaises(subprocess.CalledProcessError):
            cli("b","update","R01","--apply",data=payload)
        for thread in ["a","b"]:
            self.assertEqual(cli(thread,"check","--brief")["updated"],{"R01":["checks"]})
        self.edit("archive",reason="稍后")
        with self.assertRaises(subprocess.CalledProcessError):
            cli("a","update","R01")

    def test_next_scope_and_recovery(self):
        self.bind()
        self.index.write_text(self.index.read_text() + "\n[AC01]: requirements/R01/CHECKLIST.md\n")
        self.edit("remove", index=0)
        self.assertNotIn("本机", self.check.read_text())
        self.assertNotIn("本机", str(maintenance.next_turn(flow, self.root, "R01")))
        self.edit("recover", index=0)
        self.edit("archive", reason="试验")
        self.assertNotIn("R01", self.index.read_text())
        self.check.rename(self.check.with_suffix(".hidden"))
        self.assertFalse(maintenance.next_turn(flow, self.root)["active"])
        self.check.with_suffix(".hidden").rename(self.check)
        self.edit("create", title="后增", state="待开发", next="继续", check="检查", spec="长"*690)
        self.assertIn("长"*690, maintenance.next_turn(flow, self.root, "R02")["active"]["R02"]["spec"])
        self.edit("restore")
        self.assertEqual(list(maintenance.next_turn(flow, self.root)["active"]), ["R01", "R02"])
        self.assertTrue(self.index.read_text().endswith("[AC01]: requirements/R01/CHECKLIST.md\n"))

    def test_direct_change_and_rollback(self):
        self.bind()
        before = maintenance.next_turn(flow, self.root)
        self.check.write_text(self.check.read_text().replace("实机","网关"))
        self.assertNotEqual(before["fingerprint"], maintenance.next_turn(flow, self.root)["fingerprint"])
        self.edit("delete")
        self.assertNotIn("示例", str(maintenance.next_turn(flow, self.root, "R01")))
        self.edit("restore")
        self.assertEqual(maintenance.next_turn(flow,self.root,"R01")["active"]["R01"]["checks"][1][1], "网关")

    def test_round_trip_crud_and_revision(self):
        self.bind()
        before = self.check.read_bytes()
        initial = maintenance.editor_view(flow, self.root)
        self.edit("archive", reason="暂不推进")
        self.assertEqual("archive", model(self.root)["tasks"][0]["bin"])
        self.edit("delete")
        self.edit("restore")
        self.assertEqual("archive", model(self.root)["tasks"][0]["bin"])
        self.edit("restore")
        self.assertEqual(before, self.check.read_bytes())
        self.edit("toggle", index=0, checked=False)
        with self.assertRaises(maintenance.StaleEdit):
            maintenance.edit_requirement(flow, self.root, dict(op="delete", id="R01", revision=initial["revision"]))
        rid = self.edit("create", title="新需求", state="待开发", spec="范围", next="讨论", check="核实")["id"]
        self.edit("edit", rid, title="改名", state="进行中", spec="新范围", next="验证")
        self.edit("add", rid, text="反例")
        self.edit("toggle", rid, index=1, checked=True)
        self.edit("replace", rid, index=1, text="改动反例")
        self.edit("remove", rid, index=1)
        self.edit("recover", rid, index=0)
        task = model(self.root)["tasks"][1]
        self.assertEqual([False,"改动反例"], task["checks"][1])
        self.assertEqual("# 改名\n\n新范围\n", task["spec"])
        self.assertIn("旧结论", self.check.read_text())
        self.assertEqual("", flow.git(self.root,"status","--porcelain","--",".delivery"))

    def test_editor_rejects_unsafe_or_ambiguous_edits(self):
        self.bind()
        before = self.check.read_bytes()
        for op, params in [("add", {"text":"额外\n## 证据与决定"}),
                           ("remove", {"index":-1}), ("delete", {"rid":"../../unsafe"}),
                           ("edit", {"title":"恶意|名称", "state":"进行中", "next":"继续"}),
                           ("edit", {"title":"示例","state":"已完成","next":"结束"})]:
            with self.assertRaises(ValueError):
                self.edit(op, **params)
        self.assertEqual(before,self.check.read_bytes())
        self.edit("remove",index=0)
        with self.assertRaises(ValueError):
            self.edit("remove",index=0)
        flow.save(flow.state(self.root)/"claims.json", {"other":{}})
        with self.assertRaisesRegex(ValueError, "认领"):
            self.edit("delete")

    def test_failed_multi_file_edit_rolls_back(self):
        from unittest.mock import patch
        self.bind()
        before = self.index.read_bytes()
        atomic = flow.atomic

        def interrupt(path, data):
            if path.name == "SPEC.md":
                raise OSError("模拟写入失败")
            atomic(path, data)

        with patch.object(flow, "atomic", interrupt), self.assertRaises(OSError):
            self.edit("create",title="试用",state="待开发",spec="目标",next="继续",check="检查")
        self.assertEqual(before, self.index.read_bytes())
        self.assertEqual(1, len(model(self.root)["tasks"]))

    def test_compact_history_is_consistent_and_redacted(self):
        self.bind()
        docs = self.root / ".delivery"
        path = docs / "state/evolution.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps({"R01": [dict(at="t", before="old", spec="my_accessToken=example")]}))
        view = maintenance.editor_view(flow, self.root, compact=True)
        task = view["tasks"][0]
        self.assertTrue(task["hasTimeline"])
        self.assertNotIn("timeline", task)
        history = maintenance.timeline_view(flow, self.root, "R01", view["revision"])
        self.assertEqual(history[0]["spec"], "敏感内容已省略")
        self.assertEqual(history[0]["before"], "old")
        path.write_text("{}")
        with self.assertRaises(maintenance.StaleEdit):
            maintenance.timeline_view(flow, self.root, "R01", view["revision"])
        self.assertFalse(maintenance.editor_view(flow, self.root, compact=True)["tasks"][0]["hasTimeline"])

    def test_compact_view_checks_large_proofs_on_every_read(self):
        self.bind()
        folder = self.root / ".delivery/evidence"
        (folder / "files").mkdir(parents=True, exist_ok=True)
        path = folder / "files/sample"
        path.write_bytes(b"a"*70000)
        (folder / "manifest.json").write_text(json.dumps({"files/sample":flow.digest(path.read_bytes())}))
        maintenance.editor_view(flow, self.root, compact=True)
        path.write_bytes(b"b"*70000)
        with self.assertRaisesRegex(ValueError,"证据缺失或摘要变化"):
            maintenance.editor_view(flow, self.root, compact=True)

    def test_loopback_service_boundaries(self):
        import http.client
        import re
        import signal
        import time

        self.bind()
        entry = self.root / ".delivery/tmp/manage.html"
        proc = subprocess.Popen([sys.executable, "-B", flow.__file__, "manage", "foreground", "--no-open"],
                                cwd=self.root, stdout=subprocess.DEVNULL)
        try:
            for _ in range(100):
                if entry.exists() or proc.poll() is not None:
                    break
                time.sleep(0.05)
            self.assertTrue(entry.is_file())
            self.assertEqual(entry.stat().st_mode & 0o777, 0o600)
            host, capability = re.search(r'http://(127\.0\.0\.1:\d+)/#key=([\w-]+)', entry.read_text()).groups()
            headers = {"X-Delivery-Key": capability}

            def call(path, expected, payload=None, **extra):
                conn = http.client.HTTPConnection(host, timeout=4)
                try:
                    conn.request("GET" if payload is None else "POST", path,
                                 json.dumps(payload) if payload is not None else None, extra)
                    response = conn.getresponse()
                    self.assertEqual(response.status, expected)
                    return json.loads(response.read())
                finally:
                    conn.close()

            call("/model", 403)
            call("/model", 403, Host="unrelated.invalid", **headers)
            call("/model", 403, Origin="https://unrelated.invalid", **headers)
            call("/private", 404, **headers)
            self.assertIn("timeline", call("/model", 200, **headers)["tasks"][0])
            view = call("/model", 200, **headers, **{"X-Delivery-View":"compact"})
            self.assertNotIn("timeline", view["tasks"][0])
            history = "/timeline/R01/" + view["revision"]
            call(history, 403)
            call(history, 403, Origin="https://unrelated.invalid", **headers)
            self.assertEqual(call(history, 200, **headers), [])
            change = dict(op="toggle", id="R01", revision=view["revision"], index=1, checked=True)
            headers["Content-Type"] = "application/json"
            call("/edit", 403, change, **headers)
            call("/edit", 403, change, Origin="https://unrelated.invalid", **headers)
            headers["Origin"] = "http://" + host
            call("/edit", 200, change, **headers)
            self.assertIn("[x] 实机", self.check.read_text())
            call("/edit", 409, change, **headers)
            call(history, 409, **headers)
        finally:
            if proc.poll() is None:
                proc.send_signal(signal.SIGTERM)
            proc.wait(timeout=5)
        self.assertFalse(entry.exists())

    def test_new_requirement_can_be_resumed_and_shelved(self):
        self.bind()
        rid = self.edit("create", title="试点", state="进行中", next="继续",
                        spec="测试范围\n缺失则停止", check="核对新样本")["id"]
        prefix = f".delivery/requirements/{rid}/"
        spec, check = prefix+"SPEC.md", prefix+"CHECKLIST.md"
        selection = dict(action=dict(file=check, quote="核对新样本"),
                         basis=dict(file=spec, quote="测试范围"),
                         stop=dict(file=spec, quote="缺失则停止"))

        def cli(*args, data=None):
            return subprocess.run([sys.executable, "-B", flow.__file__, *args],
                                  cwd=self.root, input=json.dumps(data), text=True, capture_output=True)

        def align():
            return cli("align", data=dict(stamp=flow.scan(self.root)["stamp"], decision="核对试点",
                                         files=[".delivery/CHECKLIST.md",spec,check], continueFrom=selection))

        result = align()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(cli("status").stdout)["main"], rid)
        self.assertEqual(json.loads(cli("manage","list").stdout)["current"], rid)
        self.edit("archive", rid, reason="暂缓")
        self.assertIsNone(json.loads(cli("status").stdout)["main"])
        self.assertNotEqual(align().returncode, 0)
        self.edit("restore", rid)
        self.assertEqual(json.loads(cli("status").stdout)["main"], rid)
        self.edit("add",rid,text="新增边界")
        self.assertIsNone(json.loads(cli("status").stdout)["main"])
        selection["stop"] = dict(file="AGENTS.md",quote="start")
        self.assertNotEqual(align().returncode, 0)

    def test_recover_interrupted_create(self):
        from unittest.mock import patch
        self.bind()
        before = self.index.read_bytes()
        atomic = flow.atomic
        def crash(path, text):
            atomic(path, text)
            if path == self.index:
                raise SystemExit("模拟进程中断")
        with patch.object(flow, "atomic", crash), self.assertRaises(SystemExit):
            self.edit("create", title="示例二", state="进行中", next="继续", spec="范围", check="核对")
        result = subprocess.run([sys.executable, "-B", flow.__file__, "manage","list"],
                                cwd=self.root, text=True, capture_output=True, check=True)
        self.assertEqual(len(json.loads(result.stdout)["tasks"]), 1)
        self.assertEqual(before, self.index.read_bytes())
        self.assertFalse((self.index.parent/"requirements/R02").exists())

    def test_claim_scope_and_recovery_order(self):
        self.bind()
        self.edit("create", title="另一项", state="进行中", next="继续", spec="范围", check="核对")
        claim = flow.claim(self.root, "claim", dict(id="R01",owner="one",area=[".delivery/requirements/R01"]))
        self.edit("add", "R02", text="独立项")
        with self.assertRaises(ValueError):
            self.edit("add", text="冲突项")
        self.edit("add", text="第三项", token=claim["token"])
        flow.claim(self.root, "release", dict(id="R01",token=claim["token"]))
        self.edit("remove", index=0)
        self.edit("remove", index=0)
        self.edit("recover", index=0)
        self.edit("recover", index=0)
        self.assertEqual(["本机","实机","第三项"],[v for _,v in model(self.root)["tasks"][0]["checks"]])
