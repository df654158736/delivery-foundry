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
        source+=html[html.index("function proofItems("):html.index("function itemDetail(")]
        subprocess.run(["node","-"],input=source+r"""
const assert=require("node:assert/strict"),goalSeparator=" ｜用户目标：";
const researchRow=(t,name)=>Object.hasOwn(t.research,name);
const t={checks:[[false,"下载"],[false,"核对参数"]],steps:[[],[[true,"验证","传输测试"]]],
  cards:{acceptance0:["导出 · 测试"]},research:{调研:"旧版"},
  trials:[["本地 · 文件","部分通过","输出正确","回执"],["线上 · 导出","未验证","待测",""],["调研","部分通过"]],
  currentImages:{"本地 · 文件":{standard:"下载",images:["same"],run:"new"}},
  screens:["new","old"].map(run=>({key:"same",environment:"本地 · 文件",standard:"下载",run}))};
t.id="sample";
t.environments={"线上":{},"本地":{}};
t.trialEvidence=["已留现场截图","暂无现场截图"];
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
  for(let i=0;i<5;i++){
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

    def test_sparse_progress_roundtrip_and_scoped_history(self):
        self.bind()
        self.edit("update", groups=[dict(index=1,steps=[
            [False,"单页",""],[False,"多页",""],[False,"并发",""]])])
        def cli(*args, **data):
            return json.loads(subprocess.check_output(
                [sys.executable, "-IB", flow.__file__, "update", "R01", *args],
                cwd=self.root, text=True, input=json.dumps(data)))
        before = cli()
        first = cli("--apply", revision=before["revision"], progress=[
            [2,1,True,"单页通过"],[2,2,False,"样本甲漏行，见首次报告"]])
        self.assertEqual(first["readback"]["verifiedSteps"],["2.1","2.2"])
        self.assertEqual(cli("--brief")["openSteps"], dict(withEvidence=1,withoutEvidence=1))
        fix = [[2,2,False,"修正页码后甲通过，仍缺乙"]]
        second = cli("--apply", revision=first["revision"], progress=fix, validation="定向复验")
        self.assertEqual(second["readback"]["verified"],["validation"])
        self.assertTrue(cli("--apply",revision=second["revision"], progress=fix)["unchanged"])
        after = cli()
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
        self.assertIn("spec",run()["active"]["R01"])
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
            view = call("/model", 200, **headers)
            change = dict(op="toggle", id="R01", revision=view["revision"], index=1, checked=True)
            headers["Content-Type"] = "application/json"
            call("/edit", 403, change, **headers)
            call("/edit", 403, change, Origin="https://unrelated.invalid", **headers)
            headers["Origin"] = "http://" + host
            call("/edit", 200, change, **headers)
            self.assertIn("[x] 实机", self.check.read_text())
            call("/edit", 409, change, **headers)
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
