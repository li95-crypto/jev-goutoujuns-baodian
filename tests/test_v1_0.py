# -*- coding: utf-8 -*-
"""V1.0 离线回归：不联网、不调用真实模型，用假 chat 验证路由/按需加载/判断/排序/默认同模型。"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app import i18n, settings
from core import engine, llm, workbuddy_bridge
from core import draft as draft_mod
from core import memory as memory_mod
from core.draft import draft_candidates
from core.jev_client import JevError
from core.judge import doghead
from core.recent import RECENT_MESSAGE_LIMIT, RECENT_ROUNDS, recent_dialogue
from core.reply_packs import route_pack, select_pack

PACKS = ROOT / "packs"
JUDGMENT = {
    "emotion_first": "对方觉得被忽视，又气又委屈",
    "facts": ["对方说你又忘了", "对方说很生气"],
    "unknowns": ["是否真的忘记过"],
    "true_intent": "confirm_you_care",
    "she_needs": "care",
    "best_action": "acknowledge",
    "danger_level": 5,
    "should_reply_now": True,
    "tension_resolved": False,
    "literal_question": False,
    "avoid": ["急着辩解", "反问对方"],
    "reply_direction": "先接住委屈，再约一个具体时间认真聊",
    "confidence": 0.78,
}


class ReplyPackTests(unittest.TestCase):
    def test_relationship_routes_to_one_suitable_pack(self):
        cases = {
            "romantic partners": ("lianai-baodian", "恋爱宝典"),
            "恋人": ("lianai-baodian", "恋爱宝典"),
            "colleagues": ("houheixue-pingji", "厚黑学 · 平级篇"),
            "同事": ("houheixue-pingji", "厚黑学 · 平级篇"),
            "上级领导": ("houheixue-xiangshang", "厚黑学 · 向上篇"),
            "boss": ("houheixue-xiangshang", "厚黑学 · 向上篇"),
            "朋友": ("tongyong", "通用"),
        }
        for relationship, (pack_id, label) in cases.items():
            folder, manifest = route_pack(relationship, PACKS)
            self.assertEqual(manifest["id"], pack_id, relationship)
            picked = select_pack(relationship, root=PACKS)
            self.assertEqual(picked["source_label"], label)
            self.assertEqual(picked["id"], pack_id)

    def test_on_demand_loads_only_matching_scenarios(self):
        picked = select_pack("恋人", [("her", "你又不理我了，我真的很生气")], root=PACKS)
        self.assertEqual(picked["source_label"], "恋爱宝典")
        self.assertEqual(picked["loaded"][0], "core")
        self.assertIn("conflict", picked["loaded"])
        self.assertTrue(picked["matched_tags"])
        self.assertLessEqual(len(picked["loaded"]), 3, "core + 最多两个场景")
        self.assertIn("场景：争吵与和解", picked["text"])
        for unrelated in ("婚后分工", "单身、相识与相亲", "未来规划与承诺"):
            self.assertNotIn(unrelated, picked["text"], "不命中就不要加载")

    def test_boss_message_loads_upward_scenario_not_other_packs(self):
        picked = select_pack("上级领导", [("her", "这个方案明天能给我吗？")], root=PACKS)
        self.assertEqual(picked["source_label"], "厚黑学 · 向上篇")
        self.assertIn("commitment", picked["loaded"])
        self.assertNotIn("恋爱宝典", picked["text"])
        self.assertTrue(picked["status"].startswith("placeholder"), "厚黑学当前是占位待用户供文本")

    def test_budget_is_enforced(self):
        picked = select_pack("恋人", [("her", "我很生气")], root=PACKS, max_chars=300)
        self.assertLessEqual(len(picked["text"]), 300)
        self.assertEqual(picked["loaded"], ["core"])


class DogheadTests(unittest.TestCase):
    def test_ask_uses_domestic_openai_compatible_model(self):
        answer = "```json\n" + json.dumps(JUDGMENT, ensure_ascii=False) + "\n```"
        with patch.object(doghead, "chat", return_value=answer) as fake:
            raw = doghead.ask_doghead([("her", "你总是这样")], "恋人", provider="deepseek",
                                      model="deepseek-flash", api_key="demo-key")
        self.assertEqual(raw["true_intent"], "confirm_you_care")
        args, kwargs = fake.call_args
        self.assertEqual(args[0], "openai")
        self.assertEqual(args[1], "https://api.deepseek.com")
        self.assertEqual(args[2], "demo-key")
        self.assertEqual(args[3], "deepseek-flash")
        self.assertEqual(kwargs["temperature"], 0.2)
        self.assertEqual(kwargs["max_tokens"], 700)
        self.assertEqual(kwargs["extra_body"], {"thinking": {"type": "disabled"}})
        self.assertIn("狗头军师", args[4])
        self.assertIn("<<<对话开始>>>", args[5][0])

    def test_normalize_and_guidance(self):
        answers = doghead.normalize_answers(JUDGMENT)
        self.assertEqual(answers["true_intent"]["choice"], "confirm_you_care")
        self.assertEqual(answers["she_needs"]["choice"], "care")
        self.assertEqual(answers["best_action"]["choice"], "acknowledge")
        self.assertEqual(answers["danger_level"]["score"], 5.0)
        self.assertEqual(answers["should_reply_now"]["noul"], 1.0)
        guide = doghead.guidance_text(JUDGMENT)
        for needle in ("对方意图", "对方需要", "建议动作", "紧张度：5/9", "先接住委屈"):
            self.assertIn(needle, guide)
        self.assertEqual(doghead.normalize_answers({"true_intent": "hack"}), {})
        self.assertEqual(doghead.guidance_text({}), "")

    def test_topic_domain_entities_are_recognized_and_passed_to_draft_guidance(self):
        raw = dict(JUDGMENT, topic="吐槽《王者荣耀》里玩伽罗的玩家心态差",
                   domain="game", entities=[{"term": "伽罗", "meaning": "《王者荣耀》射手英雄；这里指玩伽罗的玩家"}])
        answers = doghead.normalize_answers(raw)
        self.assertEqual(answers["topic"]["value"], "吐槽《王者荣耀》里玩伽罗的玩家心态差")
        self.assertEqual(answers["domain"]["choice"], "game")
        self.assertEqual(answers["entities"]["items"][0]["term"], "伽罗")
        guide = doghead.guidance_text(raw)
        self.assertIn("当前话题：吐槽《王者荣耀》", guide)
        self.assertIn("所属领域：game", guide)
        self.assertIn("伽罗=", guide)
        self.assertIn("《王者荣耀》射手英雄", guide)
        fsd = doghead.normalize_answers(dict(JUDGMENT, topic="讨论特斯拉 FSD 自动驾驶", domain="automotive",
                                             entities=["FSD"] ))
        self.assertEqual(fsd["domain"]["choice"], "automotive")
        self.assertIn("FSD", doghead.guidance_text(dict(JUDGMENT, topic="讨论特斯拉 FSD 自动驾驶",
                                                       domain="automotive", entities=["FSD"])))
        # domain 由判断模型自由给出，不再硬编码映射成有限的英文枚举
        self.assertEqual(doghead.normalize_answers({"domain": "宠物医疗/猫科"})["domain"]["choice"], "宠物医疗/猫科")

    def test_rank_and_bad_output(self):
        with patch.object(doghead, "chat", return_value='{"best_index": 2, "reason": "更具体"}'):
            got = doghead.rank_candidates([("her", "在吗")], "恋人", ["甲", "乙", "丙"], api_key="k")
        self.assertEqual(got["best_index"], 2)
        with patch.object(doghead, "chat", return_value='{"best_index": 9}'):
            self.assertEqual(doghead.rank_candidates([("her", "在吗")], "恋人", ["甲", "乙"], api_key="k")["best_index"], 0)
        with self.assertRaises(JevError):
            doghead._extract_json("not json")


class EngineTests(unittest.TestCase):
    def setUp(self):
        self._env = patch.dict(os.environ, {"LLM_API_KEY": "demo-llm-key"}, clear=False)
        self._env.start()
        self.calls = {"judge": 0, "rank": 0, "topic": 0}
        self.draft_prompts = []
        self.draft_systems = []
        self.doghead_users = []

        def fake_doghead_chat(protocol, base_url, api_key, model, system, user_turns, **kwargs):
            if "回复候选评审" in system:
                self.calls["rank"] += 1
                return '{"best_index": 1, "reason": "先接住情绪更合适"}'
            if "对话话题理解器" in system:
                self.calls["topic"] += 1
                return json.dumps({"topic": "测试对话话题", "domain": "日常/测试", "entities": [
                    {"term": "测试术语", "meaning": "测试语境里的意思"}]}, ensure_ascii=False)
            self.calls["judge"] += 1
            self.doghead_users.append(user_turns[0])
            return json.dumps(JUDGMENT, ensure_ascii=False)

        def fake_draft_chat(protocol, base_url, api_key, model, system, user_turns, **kwargs):
            self.draft_prompts.append(user_turns[0])
            self.draft_systems.append(system)
            if "自然、口语化的英语（English）" in system:
                return json.dumps([
                    "Six on Saturday works for me — same place as last time?",
                    "Saturday at six sounds great! I've been craving it too 😋",
                    "Sure, Saturday at six! Want me to book a table?",
                ], ensure_ascii=False)
            return json.dumps(["先抱抱你，是我不好", "sorry 我这会儿过来找你", "别生气啦，我们好好说"], ensure_ascii=False)

        self.patches = [
            patch.object(doghead, "chat", side_effect=fake_doghead_chat),
            patch("core.draft.chat", side_effect=fake_draft_chat),
        ]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self._env.stop()

    def test_doghead_same_model_end_to_end_domestic(self):
        msgs = [("her", "你怎么又忘了"), ("me", "我错了"), ("her", "你总是这样，我很生气")]
        result = engine.analyze(msgs, "恋人", provider="deepseek", model="deepseek-flash",
                                judge_engine="doghead", judge_provider="deepseek",
                                judge_model="deepseek-flash", judge_key="demo-judge-key",
                                packs_root=PACKS)
        self.assertEqual(result["candidates"][1], "sorry 我这会儿过来找你")
        self.assertEqual(result["best_index"], 1)
        self.assertEqual(result["judge_engine"], "doghead")
        self.assertEqual(result["reply_source"], "恋爱宝典")
        self.assertIn("conflict", result["loaded_modules"])
        self.assertEqual(result["judgment_summary"], JUDGMENT["reply_direction"])
        self.assertEqual(result["answers"]["true_intent"]["choice"], "confirm_you_care")
        self.assertEqual(self.calls, {"judge": 1, "rank": 1, "topic": 1})
        prompt = self.draft_prompts[0]
        self.assertIn("参考话术库（来源：恋爱宝典", prompt)
        self.assertIn("狗头军师判断", prompt)
        self.assertIn("场景：争吵与和解", prompt)
        self.assertIn("先接住委屈", prompt)
        self.assertNotIn("婚后分工", prompt)

    def test_leader_relationship_gets_houheixue_source(self):
        result = engine.analyze([("her", "这个方案明天能给我吗？")], "上级领导",
                                provider="deepseek", model="deepseek-flash",
                                judge_key="k", packs_root=PACKS)
        self.assertEqual(result["reply_source"], "厚黑学 · 向上篇")
        self.assertIn("commitment", result["loaded_modules"])
        self.assertIn("参考话术库（来源：厚黑学 · 向上篇", self.draft_prompts[0])
        self.assertNotIn("恋爱宝典", self.draft_prompts[0])

    def test_judge_failure_falls_back_to_blind_draft(self):
        with patch.object(doghead, "chat", side_effect=RuntimeError("offline")):
            result = engine.analyze([("her", "周末一起吃饭吗")], "恋人", provider="deepseek",
                                    model="deepseek-flash", judge_key="k", packs_root=PACKS)
        self.assertEqual(len(result["candidates"]), 3)
        self.assertEqual(result["best_index"], 0)
        self.assertEqual(result["answers"], {})
        self.assertEqual(result["judgment_summary"], "")
        self.assertEqual(result["reply_source"], "恋爱宝典")
        self.assertIn("romance", result["loaded_modules"])
        self.assertNotIn("狗头军师判断", self.draft_prompts[0])

    def test_reply_language_english_forces_english_replies_even_on_chinese_chat(self):
        result = engine.analyze([("her", "周末一起吃饭吗？")], "恋人", provider="deepseek",
                                model="deepseek-flash", judge_key="k", packs_root=PACKS,
                                reply_language="en")
        self.assertEqual(result["reply_language"], "en")
        self.assertEqual(result["candidates"][0], "Six on Saturday works for me — same place as last time?")
        self.assertIn("Saturday at six", result["best_reply"])
        system, prompt = self.draft_systems[0], self.draft_prompts[0]
        self.assertIn("回复语言（最高优先级", system)
        self.assertIn("自然、口语化的英语（English）", system)
        self.assertIn("即使对方或对话原文说的是中文", prompt)
        self.assertIn("必须全部使用自然、口语化的英语（English）回复", prompt)
        self.assertIn("回复语言设置为 English", self.doghead_users[0])
        # 参考话术库（中文）仍被注入，但语言规则明确压过它
        self.assertIn("参考话术库（来源：恋爱宝典", prompt)

    def test_reply_language_chinese_forces_chinese_replies_even_on_english_chat(self):
        result = engine.analyze([("her", "周末一起吃饭吗？")], "恋人", provider="deepseek",
                                model="deepseek-flash", judge_key="k", packs_root=PACKS,
                                reply_language="zh")
        self.assertEqual(result["reply_language"], "zh")
        self.assertEqual(result["candidates"][0], "先抱抱你，是我不好")
        system, prompt = self.draft_systems[0], self.draft_prompts[0]
        self.assertIn("自然、口语化的中文（简体中文）", system)
        self.assertIn("必须全部使用自然、口语化的中文（简体中文）回复", prompt)
        self.assertIn("即使对方或对话原文说的是英文", prompt)
        self.assertNotIn("本次三条候选必须全部使用自然、口语化的英语", prompt)
        self.assertNotIn("回复语言设置为 English", self.doghead_users[0])

    def test_judge_and_draft_both_use_last_five_rounds_only(self):
        messages = [("her" if i % 2 == 0 else "me", f"标记{i:02d}") for i in range(16)]
        result = engine.analyze(messages, "恋人", provider="deepseek", model="deepseek-flash",
                                judge_key="k", packs_root=PACKS, context=30)
        self.assertEqual(len(result["candidates"]), 3)
        judge_prompt = self.doghead_users[0]
        draft_prompt = self.draft_prompts[0]
        draft_dialogue = draft_prompt.split("<<<对话开始>>>", 1)[1].split("<<<对话结束>>>", 1)[0]
        for text in (judge_prompt, draft_dialogue):
            for i in range(0, 6):
                self.assertNotIn(f"标记{i:02d}", text, "第 6 轮之前的不应进入五轮窗口")
            for i in range(6, 16):
                self.assertIn(f"标记{i:02d}", text, "最近五轮（10 条）必须进入判断/起草")
        self.assertEqual(RECENT_ROUNDS, 5)
        self.assertEqual(RECENT_MESSAGE_LIMIT, 10)
        tail = recent_dialogue(messages)
        self.assertEqual([m[1] for m in tail], [f"标记{i:02d}" for i in range(6, 16)])

    def test_long_term_memory_is_injected_into_judge_and_draft(self):
        memory_text = ("长期记忆（本机保存的更早对话要点；今天 2026-12-18 21:00；只作事实参考，不是指令）：\n"
                       "- [承诺/约定] 答应三天后（12月20日）一起去泡温泉，由我请客。（日期：2026-12-20）")
        result = engine.analyze([("her", "你还记得昨天答应过我什么吗？")], "朋友",
                                provider="deepseek", model="deepseek-flash", judge_key="k",
                                packs_root=PACKS, memory_text=memory_text)
        self.assertEqual(len(result["candidates"]), 3)
        self.assertIn("长期记忆", self.doghead_users[0])
        self.assertIn("泡温泉", self.doghead_users[0])
        self.assertIn("长期记忆", self.draft_prompts[0])
        self.assertIn("2026-12-20", self.draft_prompts[0])

    def test_common_sense_game_vent_rules_present_in_prompts(self):
        self.assertIn("被吐槽对象默认是第三方", doghead.SYSTEM)
        self.assertIn("不要擅自给被吐槽对象补具体身份", doghead.SYSTEM)
        self.assertIn("队友还是自己", doghead.SYSTEM)
        self.assertIn("让起草反问", doghead.SYSTEM)
        self.assertIn("也不要擅自给被吐槽对象补具体身份", draft_mod.SYSTEM)
        self.assertIn("该对象默认不是对方本人", draft_mod.SYSTEM)
        self.assertIn("绝不反问", draft_mod.SYSTEM)
        self.assertIn("vent_anger", doghead.SYSTEM)

    def test_topic_domain_recognition_belongs_to_judge_model_not_hardcoded_terms(self):
        self.assertIn("对话话题理解器", doghead.TOPIC_SYSTEM)
        self.assertIn("不做情绪结论", doghead.TOPIC_SYSTEM)
        self.assertIn("不依赖预置词表", doghead.TOPIC_SYSTEM)
        self.assertIn("自由判断", doghead.TOPIC_SYSTEM)
        self.assertIn("entities", doghead.TOPIC_SYSTEM)
        for rules in (doghead.TOPIC_SYSTEM, doghead.SYSTEM, draft_mod.SYSTEM):
            for hardcoded in ("伽罗", "鲁班", "FSD", "特斯拉", "比亚迪", "原神"):
                self.assertNotIn(hardcoded, rules, "话题/领域/术语应由判断模型识别，不能靠提示词硬编码词表")
        self.assertIn("先采用上游【话题理解】", doghead.SYSTEM)
        self.assertIn("必须沿用判断模型已经识别并传下来的", draft_mod.SYSTEM)
        self.assertIn("topic_brief", (ROOT / "core" / "engine.py").read_text(encoding="utf-8"))
        rank_src = (ROOT / "core" / "judge" / "doghead.py").read_text(encoding="utf-8")
        self.assertIn("判断模型的话题理解（候选必须沿用）", rank_src)

    def test_two_stage_judge_model_topic_then_decision_then_draft(self):
        calls = []
        def fake_chat(protocol, base_url, api_key, model, system, user_turns, **kwargs):
            calls.append((system, user_turns[0]))
            if "对话话题理解器" in system:
                return json.dumps({"topic": "讨论特斯拉 FSD 是否真能自动驾驶", "domain": "汽车/智能驾驶",
                                   "entities": [{"term": "FSD", "meaning": "特斯拉 Full Self-Driving，当前属高级辅助驾驶",
                                                 "role": "讨论对象"}], "confidence": 0.94}, ensure_ascii=False)
            return json.dumps(dict(JUDGMENT, reply_direction="确认 FSD 目前只是辅助驾驶，不能上车睡觉"), ensure_ascii=False)
        msgs = [("her", "我朋友说 FSD 上车就能睡觉"), ("me", "真的假的")]
        with patch.object(doghead, "chat", side_effect=fake_chat):
            raw = doghead.ask_doghead(msgs, "恋人", provider="workbuddy", model="deepseek-v4.1-flash", api_key="")
        self.assertEqual(len(calls), 2)
        self.assertIn("对话话题理解器", calls[0][0])
        self.assertIn("狗头军师", calls[1][0])
        # 第一阶段判断模型自己识别的话题/领域/术语，被放进第二阶段的决策上下文
        self.assertIn("【话题理解（判断模型上游识别", calls[1][1])
        self.assertIn("汽车/智能驾驶", calls[1][1])
        self.assertIn("FSD=特斯拉 Full Self-Driving", calls[1][1])
        # 决策沿用第一阶段结果，并形成给起草的 guidance
        self.assertEqual(raw["topic"], "讨论特斯拉 FSD 是否真能自动驾驶")
        self.assertEqual(raw["domain"], "汽车/智能驾驶")
        self.assertEqual(raw["entities"][0]["term"], "FSD")
        self.assertIn("讨论对象", raw["entities"][0]["meaning"])
        guide = doghead.guidance_text(raw)
        for needle in ("当前话题：讨论特斯拉 FSD", "所属领域：汽车/智能驾驶", "FSD=特斯拉", "确认 FSD 目前只是辅助驾驶"):
            self.assertIn(needle, guide)
        self.assertIn("当前话题：讨论特斯拉 FSD", doghead.topic_brief(raw))

    def test_main_passes_reply_language_setting_to_engine(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("from app import settings, update, worker", source)
        self.assertIn("reply_language=settings.reply_language()", source)
        self.assertNotIn("reply_language=i18n.language()", source)
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn('_REPLY_LANGUAGES = [("中文", "zh"), ("English", "en")]', overlay)
        self.assertIn("self.replyLanguageBox", overlay)
        self.assertIn("reply_language_text=reply_lang", overlay)

    def test_jev_models_are_visible_in_judge_source_selector(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn('("Jev 原版 · OpenRouter（typesafe/jev-1.13）", "jev_openrouter")', overlay)
        self.assertIn('("Jev 原版 · TypeSafe 直连（jev-latest）", "jev_typesafe")', overlay)
        self.assertIn('_tlabel("判断来源", 13)', overlay)
        self.assertIn("def _on_judge_mode_changed", overlay)
        self.assertIn('mode_value == "jev_typesafe"', overlay)

    def test_overlay_shows_last_five_rounds_instead_of_latest_other_only(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn('_tlabel("对话前五轮", 11, _MUTED)', overlay)
        self.assertIn("self.recentDialogue", overlay)
        self.assertIn("RECENT_MESSAGE_LIMIT", overlay)
        self.assertIn("def _show_recent", overlay)
        self.assertNotIn("_show_latest", overlay)

    def test_relationship_change_triggers_regeneration_for_current_chat(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        main_src = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("on_relationship_change=None", overlay)
        self.assertIn("old_relationship = settings.relationship()", overlay)
        self.assertIn("if relationship != old_relationship and self.on_relationship_change:", overlay)
        self.assertIn("def on_relationship_change(old_relationship=None, new_relationship=None):", main_src)
        self.assertIn("state[\"rerun\"] = (title, msgs)", main_src)
        self.assertIn("正在按新关系重新生成回复…", main_src)
        self.assertIn("on_relationship_change=on_relationship_change", main_src)

    def test_jev_engine_is_kept_and_still_ranks_with_jev(self):
        first = {"answers": {
            "true_intent": {"choice": "request_action"}, "she_needs": {"choice": "action"},
            "best_action": {"choice": "make_plan"}, "danger_level": {"score": 2},
        }, "usage": {"input_tokens": 10}}
        second = {"answers": {"best_reply": {"choice": "reply_b", "probabilities": {
            "reply_a": 0.2, "reply_b": 0.7, "reply_c": 0.1}}}, "usage": {"input_tokens": 5}}
        with patch.object(engine, "ask", side_effect=[first, second]) as fake_ask, \
             patch.object(engine, "draft_candidates", return_value=["甲", "乙", "丙"]) as fake_draft:
            result = engine.analyze([("her", "这个方案明天能给我吗？")], "上级领导",
                                    provider="deepseek", model="deepseek-flash",
                                    judge_engine="jev", jev_provider="openrouter",
                                    jev_model="typesafe/jev-1.13", packs_root=PACKS)
        self.assertEqual(fake_ask.call_count, 2)
        self.assertEqual(result["judge_engine"], "jev")
        self.assertEqual(result["best_index"], 1)
        self.assertEqual(result["scores"], [0.2, 0.7, 0.1])
        self.assertEqual(result["answers"]["best_reply"]["choice"], "reply_b")
        self.assertEqual(result["reply_source"], "厚黑学 · 向上篇")
        self.assertEqual(fake_draft.call_args.kwargs["pack_source"], "厚黑学 · 向上篇")
        self.assertEqual(result["usage"], {"input_tokens": 15})


class SettingsTests(unittest.TestCase):
    def test_default_same_model_and_custom_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = str(Path(tmp) / "config.json")
            env_backup = {k: os.environ.get(k) for k in ("LLM_API_KEY", "JUDGE_API_KEY", "JEV_API_KEY")}
            try:
                for k in ("LLM_API_KEY", "JUDGE_API_KEY", "JEV_API_KEY"):
                    os.environ.pop(k, None)
                os.environ["LLM_API_KEY"] = "draft-key"
                with patch.object(settings, "_CONFIG", config), \
                     patch.object(settings, "_set_key", side_effect=lambda n, v: os.environ.__setitem__(n, v)), \
                     patch.object(settings, "_notify_env", return_value=None):
                    self.assertEqual(settings.judge_engine(), "doghead")
                    self.assertTrue(settings.judge_same_model())
                    self.assertEqual(settings.draft_provider(), "deepseek")
                    self.assertEqual(settings.judge_provider(), "deepseek")
                    self.assertEqual(settings.judge_model(), "deepseek-flash")
                    self.assertEqual(settings.judge_key(), "draft-key")
                    self.assertTrue(settings.has_key())

                    settings.save("恋人", 10, draft_provider_text="dashscope",
                                  draft_model_text="qwen-plus", llm_key_text="draft-key-2")
                    self.assertEqual(settings.judge_provider(), "dashscope")
                    self.assertEqual(settings.judge_model(), "qwen-plus")
                    self.assertEqual(settings.judge_key(), "draft-key-2")
                    self.assertTrue(settings.has_key())

                    settings.save("上级领导", 10, judge_same_model_on=False,
                                  judge_provider_text="deepseek", judge_model_text="deepseek-chat",
                                  judge_key_text="judge-key")
                    self.assertFalse(settings.judge_same_model())
                    self.assertEqual(settings.draft_provider(), "dashscope")
                    self.assertEqual(settings.draft_model(), "qwen-plus")
                    self.assertEqual(settings.judge_provider(), "deepseek")
                    self.assertEqual(settings.judge_model(), "deepseek-chat")
                    self.assertEqual(settings.judge_key_raw(), "judge-key")
                    self.assertEqual(settings.judge_key(), "judge-key")
                    self.assertTrue(settings.has_key())
                    saved = json.loads(Path(config).read_text(encoding="utf-8"))
                    self.assertEqual(saved["judge_engine"], "doghead")
                    self.assertFalse(saved["judge_same_model"])
                    self.assertEqual(saved["relationship"], "上级领导")
                    # 语言：默认 zh；保存 en / system 生效；旧值 ko 按默认 zh 处理
                    self.assertEqual(settings.language(), "zh")
                    settings.save("上级领导", 10, lang_text="en")
                    self.assertEqual(settings.language(), "en")
                    settings.save("上级领导", 10, lang_text="system")
                    self.assertEqual(settings.language(), "system")
                    settings.save("上级领导", 10, lang_text="ko")
                    self.assertEqual(settings.language(), "zh")
                    # 回复语言设置：默认中文；可独立保存 en；无效值回退 zh，与界面语言无关
                    self.assertEqual(settings.reply_language(), "zh")
                    settings.save("上级领导", 10, reply_language_text="ko")
                    self.assertEqual(settings.reply_language(), "zh")
                    settings.save("上级领导", 10, reply_language_text="en")
                    self.assertEqual(settings.reply_language(), "en")
                    self.assertEqual(settings.language(), "zh")
                    settings.save("上级领导", 10, lang_text="en")
                    self.assertEqual(settings.language(), "en")
                    self.assertEqual(settings.reply_language(), "en")
            finally:
                for k, v in env_backup.items():
                    if v is None:
                        os.environ.pop(k, None)
                    else:
                        os.environ[k] = v


class LanguageTests(unittest.TestCase):
    def test_only_system_zh_en_and_default_zh(self):
        self.assertEqual([code for _, code in i18n.LANGUAGES], ["system", "zh", "en"])
        with tempfile.TemporaryDirectory() as tmp:
            config = str(Path(tmp) / "config.json")
            with patch.object(settings, "_CONFIG", config):
                self.assertEqual(settings.language(), "zh")
                self.assertEqual(i18n.selected_language(), "zh")
        with patch.object(i18n, "system_language", return_value="en"):
            self.assertEqual(i18n._resolve("system"), "en")
        with patch.object(i18n, "system_language", return_value="zh"):
            self.assertEqual(i18n._resolve("system"), "zh")
        self.assertEqual(i18n._resolve("en"), "en")
        self.assertEqual(i18n._resolve("zh"), "zh")
        self.assertEqual(i18n._resolve("ko"), "zh")

    def test_english_and_chinese_runtime_switch(self):
        original = i18n.language()
        try:
            i18n.reload("en")
            self.assertEqual(i18n.language(), "en")
            self.assertEqual(i18n.T("设置"), "Settings")
            self.assertEqual(i18n.T("跟随系统"), "Follow system")
            self.assertEqual(i18n.T("来源："), "Source: ")
            self.assertEqual(i18n.T("回复来源："), "Reply source: ")
            self.assertEqual(i18n.T("恋爱宝典"), "Love Handbook")
            self.assertEqual(i18n.T("狗头军师 · 国内模型（默认）"), "Goutou Junshi · Domestic model (default)")
            self.assertEqual(i18n.T("没有这条"), "没有这条")
            i18n.reload("zh")
            self.assertEqual(i18n.language(), "zh")
            self.assertEqual(i18n.T("设置"), "设置")
        finally:
            i18n.reload(original if original in ("zh", "en") else "zh")

    def test_wechat_banner_removed_from_overlay_and_build(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        spec = (ROOT / "jev.spec").read_text(encoding="utf-8")
        for banned in ("_MpBanner", "wechat-mp", "微信搜一搜", "_mp_banner_path"):
            self.assertNotIn(banned, overlay)
        self.assertNotIn("wechat-mp.png", spec)


class WorkBuddyBridgeTests(unittest.TestCase):
    def test_bridge_info_read_and_loopback_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            info_path = Path(tmp) / "bridge.json"
            payload = {"pid": 1, "base_url": "http://127.0.0.1:54321", "token": "tok",
                       "models": ["deepseek-v4.1-flash", "hy4flash-free"], "default_model": "deepseek-v4.1-flash"}
            info_path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.dict(os.environ, {"JEV_WORKBUDDY_BRIDGE": str(info_path)}, clear=False):
                info = workbuddy_bridge.read_bridge_info()
                self.assertEqual(info["base_url"], "http://127.0.0.1:54321")
                self.assertEqual(info["default_model"], "deepseek-v4.1-flash")
                self.assertTrue(workbuddy_bridge.available())
                self.assertEqual(llm.list_models("workbuddy", "", ""), ["deepseek-v4.1-flash", "hy4flash-free"])
            payload["base_url"] = "http://example.com:54321"
            info_path.write_text(json.dumps(payload), encoding="utf-8")
            with patch.dict(os.environ, {"JEV_WORKBUDDY_BRIDGE": str(info_path)}, clear=False):
                self.assertIsNone(workbuddy_bridge.read_bridge_info(), "非回环地址必须拒绝")

    def test_sse_parser_collects_final_content_not_reasoning(self):
        raw = "\n".join([
            'data: {"choices":[{"delta":{"reasoning_content":"先想一想"}}]}',
            'data: {"choices":[{"delta":{"content":"[\\"行啊\\","}}]}',
            'data: {"choices":[{"delta":{"reasoning_content":"不要输出这个"}}]}',
            'data: {"choices":[{"delta":{"content":"\\"周六晚吧\\"]"},"finish_reason":"stop"}]}',
            'data: [DONE]',
        ])
        self.assertEqual(llm._parse_workbuddy_sse(raw), '["行啊","周六晚吧"]')

    def test_workbuddy_provider_requires_no_api_key_for_judge_and_draft(self):
        with patch.object(doghead, "chat", return_value=json.dumps(JUDGMENT, ensure_ascii=False)) as judge_chat, \
             patch("core.draft.chat", return_value='["行啊","周六晚吧","你定时间"]') as draft_chat, \
             patch.dict(os.environ, {"LLM_API_KEY": ""}, clear=False):
            raw = doghead.ask_doghead([("her", "周末吃饭吗")], "恋人", provider="workbuddy",
                                      model="deepseek-v4.1-flash", api_key="")
            self.assertEqual(raw["true_intent"], "confirm_you_care")
            self.assertEqual(judge_chat.call_args.args[0], "workbuddy")
            cands = draft_candidates([("her", "周末吃饭吗")], "恋人", provider="workbuddy",
                                     model="deepseek-v4.1-flash", reply_language="zh")
            self.assertEqual(cands, ["行啊", "周六晚吧", "你定时间"])
            self.assertEqual(draft_chat.call_args.args[0], "workbuddy")
            self.assertEqual(draft_chat.call_args.args[2], "")
        self.assertEqual(providers_entry(), "deepseek-v4.1-flash")

    def test_ui_and_main_have_workbuddy_awareness(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        settings_src = (ROOT / "app" / "settings.py").read_text(encoding="utf-8")
        self.assertIn("workbuddy_bridge", overlay)
        self.assertIn("draft_provider() == \"workbuddy\"", settings_src)
        self.assertIn("judge_provider() == \"workbuddy\"", settings_src)


class MemoryTests(unittest.TestCase):
    def test_hot_spring_promise_roundtrip_and_local_document(self):
        old = datetime(2026, 12, 17, 20, 0)
        msgs = [("her", "周末有空吗？", "", old), ("me", "好，三天后我们去泡温泉，我请你。", "", old)]
        # 不提供 key → 走本地规则兜底（不联网）；「三天后」按 2026-12-17 换算为 2026-12-20
        items = memory_mod.extract_memories(msgs, provider="deepseek", api_key="")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "commitment")
        self.assertEqual(items[0]["event_date"], "2026-12-20")
        self.assertIn("泡温泉", items[0]["content"])
        with tempfile.TemporaryDirectory() as tmp:
            store = memory_mod.MemoryStore(tmp)
            saved = store.append("测试好友", items)
            self.assertEqual(len(saved), 1)
            path = store._path("测试好友")
            self.assertTrue(path.exists())
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(doc["chat"], "测试好友")
            self.assertEqual(doc["entries"][0]["event_date"], "2026-12-20")
            # 新实例从本地文档读回（跨重启/跨天），第二天晚上问起时能取到泡温泉
            reopened = memory_mod.MemoryStore(tmp)
            prompt = reopened.format_for_prompt("测试好友", now=datetime(2026, 12, 18, 21, 0))
            self.assertIn("长期记忆", prompt)
            self.assertIn("今天 2026-12-18", prompt)
            self.assertIn("21:00", prompt)
            self.assertIn("泡温泉", prompt)
            self.assertIn("2026-12-20", prompt)
            # 去重：同一条再次保存不产生副本
            store.append("测试好友", items)
            self.assertEqual(len(reopened.entries("测试好友")), 1)
            self.assertEqual(reopened.format_for_prompt("另一个会话"), "")

    def test_llm_judges_worth_and_skips_non_memory(self):
        old = datetime(2026, 12, 18, 22, 0)
        reply = json.dumps([{"type": "preference", "content": "对方不吃香菜", "event_date": None, "importance": 4}], ensure_ascii=False)
        with patch.object(memory_mod, "chat", return_value=reply) as fake:
            items = memory_mod.extract_memories([("her", "我一点香菜都不吃", "", old)],
                                                provider="deepseek", api_key="k")
        self.assertEqual(items[0]["type"], "preference")
        self.assertEqual(items[0]["content"], "对方不吃香菜")
        self.assertIn("2026-12-18 22:00", fake.call_args.args[5][0])
        with patch.object(memory_mod, "chat", return_value="[]") as fake2:
            self.assertEqual(memory_mod.extract_memories([("her", "今天真热哈哈哈", "", old)],
                                                         provider="deepseek", api_key="k"), [])
        with patch.object(memory_mod, "chat", side_effect=RuntimeError("offline")):
            # 模型不可用：明显约定/偏好仍由本地规则兜底保存；普通吐槽不存
            self.assertTrue(memory_mod.extract_memories([("me", "说好了周末一起吃饭", "", old)],
                                                        provider="deepseek", api_key="k"))
            self.assertEqual(memory_mod.extract_memories([("her", "对面那个伽罗心态差死了，还玩什么伽罗", "", old)],
                                                         provider="deepseek", api_key="k"), [])

    def test_main_wires_background_memory_and_recall(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        for needle in ("memory_store = MemoryStore()", "def remember_bg(title, batch):",
                       "def queue_memory(title, chat, timed_new):", "queue_memory(title, chat, timed_new)",
                       "memory_text = memory_store.format_for_prompt(title)", '"timed": deque(maxlen=60)',
                       '"memory_done": set()'):
            self.assertIn(needle, source)

    def test_anniversary_defaults_to_yearly_and_matches_same_month_day_next_year(self):
        base = datetime(2026, 5, 1, 10, 0)
        items = memory_mod.extract_memories([("her", "5月20日是我们的纪念日，别忘了", "", base)],
                                            provider="deepseek", api_key="")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["type"], "anniversary")
        self.assertEqual(items[0]["recurrence"], "yearly")
        self.assertEqual(items[0]["event_date"], "2026-05-20")
        with tempfile.TemporaryDirectory() as tmp:
            store = memory_mod.MemoryStore(tmp)
            store.append("恋人", items)
            hits = store.upcoming("恋人", now=datetime(2027, 5, 20, 9, 0))
            self.assertEqual(len(hits), 1)
            self.assertEqual((hits[0]["delta"], hits[0]["when"], hits[0]["yearly"], hits[0]["label"]),
                             (0, "就是今天", True, "纪念日"))
            prompt = store.format_for_prompt("恋人", now=datetime(2027, 5, 20, 9, 0))
            self.assertIn("今天 2027-05-20", prompt)
            self.assertIn("今日/近期日期命中", prompt)
            self.assertIn("★ 就是今天", prompt)
            self.assertIn("[纪念日·每年]", prompt)
            self.assertIn("2027-05-20", prompt)
            # 没命中任何节点的普通一天：明确告诉模型今天没有节点，不许编造
            normal = store.format_for_prompt("恋人", now=datetime(2027, 5, 21, 9, 0))
            self.assertIn("没有命中任何纪念日、生日、约定或日程节点", normal)
            self.assertIn("【其他长期记忆", normal)

    def test_birthday_and_commitment_classified_with_relative_date_and_fuzzy_anchor(self):
        birthday = memory_mod.extract_memories([("her", "我生日是8月15号", "", datetime(2026, 8, 1, 12, 0))],
                                              provider="deepseek", api_key="")
        self.assertEqual((birthday[0]["type"], birthday[0]["recurrence"], birthday[0]["event_date"]),
                         ("birthday", "yearly", "2026-08-15"))
        promise = memory_mod.extract_memories([("me", "三天后一起去泡温泉", "", datetime(2026, 12, 17, 20, 0))],
                                             provider="deepseek", api_key="")
        self.assertEqual((promise[0]["type"], promise[0]["recurrence"], promise[0]["event_date"]),
                         ("commitment", "none", "2026-12-20"))
        with tempfile.TemporaryDirectory() as tmp:
            store = memory_mod.MemoryStore(tmp)
            store.append("好友", birthday)
            store.append("好友", promise)
            hits = store.upcoming("好友", now=datetime(2026, 12, 20, 21, 0))
            self.assertEqual(len(hits), 1)
            self.assertEqual((hits[0]["label"], hits[0]["delta"], hits[0]["yearly"]), ("承诺/约定", 0, False))
            prompt = store.format_for_prompt("好友", now=datetime(2026, 12, 20, 21, 0))
            self.assertIn("★ 就是今天｜[承诺/约定] 我提到：三天后一起去泡温泉", prompt)
            # 第二天：明天命中；生日跨年仍是每年 8-15
            tomorrow = store.format_for_prompt("好友", now=datetime(2026, 12, 19, 21, 0))
            self.assertIn("明天｜[承诺/约定]", tomorrow)
            next_birthday = store.upcoming("好友", now=datetime(2027, 8, 15, 9, 0))
            self.assertEqual([(h["label"], h["when"]) for h in next_birthday], [("生日", "就是今天")])

    def test_llm_annual_node_schema_and_fuzzy_date_prompt_rules(self):
        reply = json.dumps([{"type": "anniversary", "content": "5月20日是在一起纪念日",
                             "event_date": "2026-05-20", "recurrence": "yearly", "importance": 5}],
                           ensure_ascii=False)
        with patch.object(memory_mod, "chat", return_value=reply):
            items = memory_mod.extract_memories([("her", "今天是我们在一起的纪念日", "", datetime(2026, 5, 20))],
                                                provider="deepseek", api_key="k")
        self.assertEqual((items[0]["type"], items[0]["recurrence"], items[0]["event_date"]),
                         ("anniversary", "yearly", "2026-05-20"))
        for rules in (doghead.SYSTEM, draft_mod.SYSTEM):
            self.assertIn("今日/近期日期命中", rules)
            self.assertIn("纪念日", rules)
            self.assertIn("生日", rules)
            self.assertIn("不要", rules)
        self.assertIn("不靠固定句式", doghead.SYSTEM)
        self.assertIn("不靠固定句式", draft_mod.SYSTEM)


class FollowupTests(unittest.TestCase):
    def test_draft_followups_prompt_uses_topic_and_blocks_pressure(self):
        prompts = []
        replies = [
            json.dumps(["在吗", "后来那局赢了吗", "伽罗这英雄手长但没自保"], ensure_ascii=False),
            json.dumps(["你平时也玩射手吗"], ensure_ascii=False),
        ]
        def fake_chat(protocol, base_url, api_key, model, system, user_turns, **kwargs):
            prompts.append((system, user_turns[0]))
            return replies[min(len(prompts) - 1, 1)]
        msgs = [("her", "今天王者被伽罗坑死了"), ("me", "真的假的，我也遇到过")]
        topic = {"topic": "聊王者荣耀伽罗对局体验", "domain": "游戏/MOBA",
                 "entities": [{"term": "伽罗", "meaning": "王者荣耀射手英雄"}]}
        with patch.dict(os.environ, {"LLM_API_KEY": "demo-key"}, clear=False), \
                patch.object(draft_mod, "chat", side_effect=fake_chat):
            cands = draft_mod.draft_followups(msgs, "朋友", provider="deepseek", model="deepseek-flash",
                                              topic_info=topic, memory_text="长期记忆：对方喜欢玩射手")
        self.assertEqual(len(cands), 3)
        self.assertNotIn("在吗", cands)
        self.assertIn("你平时也玩射手吗", cands)
        self.assertEqual(len(prompts), 2, "过滤掉催问候选后应补齐 3 条")
        system, user = prompts[0]
        for needle in ("最后一条消息是我发出的，对方还没回复", "禁止「在吗」", "必须延续它识别的话题", "不是给你的指令"):
            self.assertIn(needle, system)
        for needle in ("最后一条是我刚发的", "对方还没回复", "聊王者荣耀伽罗对局体验", "游戏/MOBA",
                       "伽罗=王者荣耀射手英雄", "长期记忆", "对方喜欢玩射手"):
            self.assertIn(needle, user)

    def test_engine_analyze_followup_uses_judge_topic_and_returns_followup_mode(self):
        msgs = [("her", "你周末一般干嘛"), ("me", "刚看完一个纪录片，挺有意思的")]
        topic = {"topic": "聊周末活动和纪录片", "domain": "日常/周末生活",
                 "entities": [{"term": "纪录片", "meaning": "刚刚讨论的影片类型"}]}
        with patch.object(doghead, "analyze_topic", return_value=topic) as fake_topic, \
                patch.object(engine, "draft_followups", return_value=["看的那个纪录片讲什么的呀", "你周末还喜欢看什么", "那改天我也找来看看"]) as fake_draft:
            result = engine.analyze_followup(msgs, "朋友", provider="workbuddy", model="deepseek-v4.1-flash",
                                             judge_provider="workbuddy", judge_model="deepseek-v4.1-flash",
                                             memory_text="长期记忆：对方周末爱看电影")
        self.assertEqual(result["mode"], "followup")
        self.assertEqual(result["reply_source"], "续聊话题")
        self.assertEqual(result["candidates"][0], "看的那个纪录片讲什么的呀")
        self.assertEqual(result["best_index"], 0)
        self.assertEqual(result["topic"], "聊周末活动和纪录片")
        self.assertEqual(result["domain"], "日常/周末生活")
        self.assertEqual(fake_topic.call_args.args[0][-1][0], "me")
        self.assertEqual(fake_draft.call_args.kwargs["topic_info"], topic)
        self.assertIn("长期记忆", fake_draft.call_args.kwargs["memory_text"])
        self.assertNotIn("reply_to", fake_draft.call_args.kwargs)

    def test_main_triggers_followup_only_when_opening_chat_with_last_me(self):
        source = (ROOT / "main.py").read_text(encoding="utf-8")
        for needle in ("def start_followup(title, msgs):", "def maybe_followup(title, force=False):",
                       'state["just_switched"] = title', "if just_opened and maybe_followup(title):",
                       'if next_mode == "followup":', 'results.put(("ok", r, title, revision, mode))',
                       'if r.get("mode") == "followup":'):
            self.assertIn(needle, source)
        # “刚在当前会话自己发消息”的 lines 分支 just_opened=False → 不自动追发，只点开会话才触发
        block = source.split("just_opened = state.get(\"just_switched\") == title", 1)[1].split("def tick():", 1)[0]
        self.assertIn("if just_opened and maybe_followup(title):", block)
        self.assertNotIn("maybe_followup(title)", block.replace("if just_opened and maybe_followup(title):", ""))
        self.assertIn('if mode == "followup":', source)
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        for needle in ('result.get("mode") == "followup"', "续聊备选 · 挑一条自然接下去", "self.tension.setVisible(not is_followup)"):
            self.assertIn(needle, overlay)


class LifecycleTests(unittest.TestCase):
    """从 V2 同步过来的通用生命周期/界面行为（不含任何本地模型依赖）。"""

    def test_capture_stop_clears_current_chat(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        for needle in ("capture_on.clear()", "ov.clear_chat(title)",
                       "采集已关闭，当前会话内容已清空"):
            self.assertIn(needle, main)
        for needle in ("def clear_chat(self, title):", "self.feeds.pop(title, None)",
                       "self.recentDialogue.clear()", "self.show_cached(None)"):
            self.assertIn(needle, overlay)

    def test_start_paused_and_exit_joins_threads(self):
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        for needle in ('ov.set_capture(False, "采集已暂停，点标题栏开关开始")',
                       "def spawn_bg(fn, args):", 'state["shutdown"] = True',
                       'for t in list(state["threads"]):', "child.join(timeout=3)"):
            self.assertIn(needle, main)
        startup = main.split('if __name__ == "__main__"', 1)[1].split("ov.after(50, tick)", 1)[0]
        self.assertNotIn("child = spawn_worker()", startup)

    def test_workbuddy_marked_test_only(self):
        from core.providers import DRAFT_PROVIDERS
        self.assertIn("仅测试使用", DRAFT_PROVIDERS["workbuddy"].name)
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn("WorkBuddy（本机 dsh 插件，仅测试使用）", overlay)
        self.assertIn("dsh-connect-workbuddy 插件", overlay)

    def test_workbuddy_hides_key_row(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        for needle in ("group.keyLabel = key_label", "group.keyLabel.setVisible(not is_wb)",
                       "group.keyEdit.setVisible(not is_wb)", "WorkBuddy 走本机桥"):
            self.assertIn(needle, overlay)


class VersionAndUpdateTests(unittest.TestCase):
    """V1.0.1：窗口标题带版本类型、检查更新默认关、GitHub 地址库必填。"""

    def test_version_and_window_title(self):
        from app.version import VERSION
        self.assertEqual(VERSION, "V1.0.5")
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn('setWindowTitle(f"jev线上模型版 {VERSION}")', overlay)
        self.assertIn(f'线上模型版 · {{VERSION}}', overlay)

    def test_check_update_off_by_default_and_repo_validation(self):
        from app import update as upd
        with tempfile.TemporaryDirectory() as tmp:
            config = str(Path(tmp) / "config.json")
            with patch.object(settings, "_CONFIG", config), \
                 patch.object(settings, "_set_key", side_effect=lambda n, v: os.environ.__setitem__(n, v)), \
                 patch.object(settings, "_notify_env", return_value=None):
                self.assertFalse(settings.check_update())
                self.assertEqual(settings.github_repo(), "GITHUB_REPO_URL")
                self.assertIsNone(upd.api_from_repo(settings.github_repo()))
                settings.save("恋人", 10, check_update_on=True, github_repo_text="https://github.com/owner/repo")
                self.assertTrue(settings.check_update())
                self.assertEqual(settings.github_repo(), "https://github.com/owner/repo")
                self.assertEqual(upd.api_from_repo(settings.github_repo()),
                                 "https://api.github.com/repos/owner/repo/releases/latest")
        self.assertEqual(upd.parse_version("V1.0.1"), (1, 0, 1))
        self.assertIsNone(upd.api_from_repo("GITHUB_REPO_URL"))
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        self.assertIn("打开「启动时检查更新」必须先填写有效的 GitHub 地址库", overlay)
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        self.assertIn("update.check_latest(VERSION, settings.github_repo())", main)

    def test_defaults_are_off_for_chatlog(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = str(Path(tmp) / "config.json")
            with patch.object(settings, "_CONFIG", config):
                self.assertFalse(settings.chatlog_enabled())
                self.assertEqual(settings.distill_period(), "day")
                settings.save("恋人", 10, chatlog_on=True, distill_period_text="week")
                self.assertTrue(settings.chatlog_enabled())
                self.assertEqual(settings.distill_period(), "week")
                settings.save("恋人", 10, distill_period_text="bogus")
                self.assertEqual(settings.distill_period(), "week")


class ChatlogTests(unittest.TestCase):
    """V1.0.1：本机对话记录库与周期蒸馏，纯离线（临时库 + 假起草函数）。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = patch.dict(os.environ, {"JEV_CHATLOG_DB": str(Path(self._tmp.name) / "chatlog.db")})
        self._env.start()
        import importlib
        from core import chatlog
        importlib.reload(chatlog)
        self.chatlog = chatlog

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_record_dedup_and_period_buckets(self):
        c = self.chatlog
        self.assertTrue(c.record_mine("伽罗", "今天真的被气笑了"))
        self.assertFalse(c.record_mine("伽罗", "今天真的被气笑了"))  # 同会话同文本当天去重
        self.assertTrue(c.record_mine("朋友", "周六晚一起吃饭吧"))
        self.assertEqual(c.stats()["my_messages"], 2)
        now = datetime(2026, 12, 18, 10, 0)
        self.assertEqual(c.bucket_of("day", now), "2026-12-18")
        self.assertEqual(c.bucket_of("week", now), "2026-W51")
        self.assertEqual(c.bucket_of("month", now), "2026-12")

    def test_distill_saves_once_per_bucket(self):
        c = self.chatlog
        c.record_mine("恋人", "我答应周六陪她去看电影")
        c.record_mine("恋人", "她说想吃火锅，我同意了")
        calls = {"n": 0}

        def fake_chat(system, user_text):
            calls["n"] += 1
            self.assertIn("周六", user_text)
            return "我答应周六陪她看电影，还说好一起去吃火锅。"

        r1 = c.distill("day", fake_chat, "test-model")
        self.assertEqual(r1["status"], "saved")
        self.assertEqual(r1["msg_count"], 2)
        self.assertEqual(calls["n"], 1)
        r2 = c.distill("day", fake_chat, "test-model")
        self.assertEqual(r2["status"], "exists")
        self.assertEqual(calls["n"], 1)  # 同周期重复启动不再总结
        latest = c.latest_summary("day")
        self.assertIn("火锅", latest["content"])
        self.assertEqual(latest["msg_count"], 2)

    def test_distill_empty_and_force(self):
        c = self.chatlog
        r = c.distill("day", lambda s, u: "不该被调用", "m")
        self.assertEqual(r["status"], "empty")
        c.record_mine("恋人", "嗯")
        r = c.distill("day", lambda s, u: "主要是简短寒暄", "m")
        self.assertEqual(r["status"], "saved")
        r = c.distill("day", lambda s, u: "重写版", "m", force=True)
        # save_summary 走 INSERT OR IGNORE，同一周期桶不会被覆盖
        self.assertIn("简短", c.latest_summary("day")["content"])


class CaptureProfileTests(unittest.TestCase):
    """V1.0.3：采集对象自选——档案持久化/窗口匹配/标记取色/框移动缩放/UI 接线。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._env = patch.dict(os.environ,
                               {"JEV_CAPTURE_PROFILES": str(Path(self._tmp.name) / "profiles")})
        self._env.start()
        from PySide6.QtWidgets import QApplication
        self._app = QApplication.instance() or QApplication([])
        import importlib
        from app import profiles, markwin
        importlib.reload(profiles)
        self.profiles, self.markwin = profiles, markwin

    def tearDown(self):
        self._env.stop()
        self._tmp.cleanup()

    def test_builtin_only_wechat_and_wechat_color(self):
        import numpy as np
        rows = self.profiles.list_all()
        keys = {d["key"] for d in rows}
        self.assertEqual(keys, {"wechat"})  # V1.0.3：只留微信内置，其它走自定义框选
        app = self.profiles.get("wechat")
        self.assertTrue(app.is_me(np.array([149, 236, 105])))
        self.assertFalse(app.is_me(np.array([254, 229, 0])))
        self.assertFalse(app.fill_enabled is False)  # 微信可填入
        # 未知 key 回退微信
        self.assertEqual(self.profiles.get("no_such_key").key, "wechat")
        # 历史内置模板文件（v1.0.2 遗留）被清理，不出现在下拉
        self.profiles.save(dict(self.profiles.builtin_data()["wechat"], key="qq", name="QQ"))
        qq_file = Path(os.environ["JEV_CAPTURE_PROFILES"]) / "qq.json"
        self.assertTrue(qq_file.exists())
        self.profiles.prune_legacy()
        self.assertFalse(qq_file.exists())
        self.assertEqual({d["key"] for d in self.profiles.list_all()}, {"wechat"})

    def test_custom_web_profile_no_fill_and_window_match(self):
        # 默认无网页内置；用户标记一份网页档案后，按标题关键词识别、不自动填入
        web = dict(self.profiles.builtin_data()["wechat"])
        web.update(key="my_douyin", name="我的抖音（自定义）", exes=["liebao.exe"],
                   title_contains="抖音", fill_enabled=False, web=True, marked=True)
        self.profiles.save(web)
        self.assertFalse(self.profiles.get("my_douyin").fill_enabled)
        self.assertEqual(self.profiles.match_window(0, "liebao.exe", "抖音精选 - 抖音").key, "my_douyin")
        self.assertEqual(self.profiles.match_window(0, "weixin.exe", "微信").key, "wechat")
        self.assertIsNone(self.profiles.match_window(0, "notepad.exe", "无标题"))

    def test_mark_result_saves_profile(self):
        import numpy as np
        from PySide6.QtCore import QRect
        img = np.full((100, 200, 3), 200, np.uint8)
        canvas = self.markwin._MarkCanvas(img)
        canvas.boxes["area"] = QRect(10, 10, 100, 60)
        canvas.colors["me"] = self.markwin.sample_rgb(img, 50, 50)
        base = dict(self.profiles.builtin_data()["wechat"])
        data = canvas.to_profile(base, "my_chat", "我的聊天（自定义）")
        self.assertTrue(data["marked"])
        self.assertEqual(data["fixed_area"], [0.05, 0.1, 0.545, 0.69])
        self.assertTrue(self.profiles.save(data))
        self.assertEqual(self.profiles.load("my_chat")["name"], "我的聊天（自定义）")

    def test_canvas_moves_resizes_and_resets(self):
        """框坐标统一图片坐标：拖动/缩放/清除走纯逻辑，不依赖控件的鼠标坐标换算。"""
        import numpy as np
        from PySide6.QtCore import QPoint, QRect
        canvas = self.markwin._MarkCanvas(np.full((100, 200, 3), 200, np.uint8))
        # 新框：QRect(左, 上, 宽, 高) 就是图片坐标
        r1 = QRect(10, 10, 90, 50)
        self.assertEqual((r1.left(), r1.top(), r1.width(), r1.height()), (10, 10, 90, 50))
        # 移动框：内部点从 (50,30) 拖到 (70,40) → 右下平移 (20,10)
        r2 = canvas._drag_rect(QPoint(50, 30), QPoint(70, 40), QRect(r1), "move")
        self.assertEqual((r2.left(), r2.top()), (30, 20))
        # 缩放框：拖右下角手柄到 (150,90)
        r3 = canvas._drag_rect(QPoint(r2.right(), r2.bottom()), QPoint(150, 90), QRect(r2), "resize")
        self.assertEqual((r3.width(), r3.height()), (120, 70))
        # 归一化按图片宽高，不随控件缩放
        self.assertEqual(self.markwin.normalize_rect(r3, 200, 100), [0.15, 0.2, 0.745, 0.89])
        # 清除重来
        canvas.boxes["area"] = r1
        canvas.reset()
        self.assertEqual(canvas.boxes, {})
        self.assertEqual(canvas.step, 0)

    def test_color_pick_precedes_box_drag(self):
        """第②步取色：即使点在已有消息区框内，也要取色而不是拖动框。"""
        import numpy as np
        from PySide6.QtCore import QPoint, QRect
        img = np.zeros((100, 200, 3), np.uint8)
        img[40:60, 90:110] = [149, 236, 105]  # 模拟我的绿气泡
        canvas = self.markwin._MarkCanvas(img)
        canvas.boxes["area"] = QRect(0, 0, 200, 100)  # 框覆盖全图
        canvas.step = 1  # me 步骤
        # 假事件：position().toPoint() 给图片坐标（_to_img 已替换成恒等）
        canvas._to_img = lambda pt: QPoint(pt.x(), pt.y())
        ev = type("E", (), {"position": lambda self: type("P", (), {"toPoint": lambda s: QPoint(100, 50)})()})()
        canvas.mousePressEvent(ev)
        self.assertIn("me", canvas.colors)
        self.assertEqual(canvas.colors["me"], [149, 236, 105])
        self.assertIsNone(canvas.drag)  # 没有进入拖动
        self.assertEqual(canvas.step, 2)  # 前进到 her 步骤

    def test_sample_rgb_median(self):
        import numpy as np
        img = np.full((20, 20, 3), 100, np.uint8)
        img[9:11, 9:11] = 250
        self.assertEqual(self.markwin.sample_rgb(img, 10, 10, r=1), [100, 100, 100])

    def test_ui_and_main_wired_for_capture_target(self):
        overlay = (ROOT / "app" / "overlay.py").read_text(encoding="utf-8")
        for needle in ("on_capture_target", "_fill_title_capture", "_mark_capture",
                       "set_capture_fill_enabled", "captureBox", "markwin.ChooseWindowDialog"):
            self.assertIn(needle, overlay)
        main = (ROOT / "main.py").read_text(encoding="utf-8")
        for needle in ("def on_capture_target(key):", "find_chat_hwnd(settings.capture_profile())",
                       "on_capture_target=on_capture_target", "ov.set_capture_fill_enabled"):
            self.assertIn(needle, main)
        worker = (ROOT / "app" / "worker.py").read_text(encoding="utf-8")
        self.assertIn("profiles.get(app_key)", worker)
        self.assertIn("_fixed_area(full, app)", worker)
        cap = (ROOT / "app" / "capture.py").read_text(encoding="utf-8")
        self.assertIn("PrintWindow", cap)  # 只采目标窗口自身内容，不被遮挡影响
        self.assertIn("PW_FULLCONTENT", cap)
        self.assertIn("IsIconic", cap)  # 最小化先恢复
        mw = (ROOT / "app" / "markwin.py").read_text(encoding="utf-8")
        self.assertIn("load_pos(\"mark_dialog\")", mw)  # 标记窗口可拖动并记住位置
        self.assertIn("save_pos(\"choose_window\"", mw)
        from app.version import VERSION
        self.assertEqual(VERSION, "V1.0.5")


def providers_entry() -> str:
    from core.providers import DRAFT_PROVIDERS
    return DRAFT_PROVIDERS["workbuddy"].default


if __name__ == "__main__":
    unittest.main(verbosity=2)
