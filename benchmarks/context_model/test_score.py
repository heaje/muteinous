import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import score


class ScoreTests(unittest.TestCase):
    def row(self, item, label, p, *, error=None, mass=1.0, category="deity", split="test", subtype="literal", under=False):
        return {"run_id":"r","model":"m","route":"x","item_id":item,"split":split,
                "category":category,"label":label,"underdetermined":under,"p_censor":p,
                "logit_yes":0,"logit_no":0,"yes_id":1,"no_id":2,"mass_yn":mass,
                "top1":"yes","n_prompt_tokens":10,"latency_s":.1,"error":error,
                "subtype":subtype,"unresolved":error is not None or p is None or mass < .5}

    def test_wilson_known_values(self):
        ci=score.wilson(5,10)
        self.assertAlmostEqual(ci["low"],0.2365895936,places=8)
        self.assertAlmostEqual(ci["high"],0.7634104064,places=8)

    def test_known_accuracy_and_unresolved_counts_as_error(self):
        rows=[self.row("a","censor",.9),self.row("b","keep",.1),self.row("c","censor",.9,error="failed"),self.row("d","keep",.8)]
        s=score.score(rows,.5)
        self.assertEqual(s["accuracy"]["value"],.5)
        self.assertEqual(s["unresolved"]["count"],1)
        self.assertEqual(s["false_censor"]["count"],1)
        self.assertEqual(s["correct"],2)
        self.assertEqual(sum(x["correct"] for x in s["categories"].values()),2)
        self.assertEqual(sum(x["correct"] for x in s["subtypes"].values()),2)
        self.assertIn("two-sided 95% Wilson",s["accuracy"]["wilson95"]["label"])

    def test_calibration_perfect_and_miscalibrated(self):
        good=[self.row("a","censor",1.0),self.row("b","keep",0.0)]
        bad=[self.row("a","censor",.6),self.row("b","keep",.6)]
        self.assertAlmostEqual(score.score(good,.5)["calibration"]["brier"],0)
        self.assertEqual(score.score(good,.5)["calibration"]["ece_10_bin"],0)
        self.assertAlmostEqual(score.score(bad,.5)["calibration"]["brier"],.26)
        self.assertGreater(score.score(bad,.5)["calibration"]["ece_10_bin"],0)

    def test_calibration_confidence_is_probability_of_threshold_chosen_answer(self):
        rows=[self.row("a","censor",.3),self.row("b","keep",.1)]
        result=score.score(rows,.15)
        self.assertEqual(score.pred(rows[0],.15),"censor")
        self.assertEqual(score.decision_confidence(rows[0],.15),.3)
        self.assertEqual(result["calibration"]["bins"][3]["mean_confidence"],.3)
        self.assertEqual(result["low_confidence"]["n"],1)
        self.assertEqual(result["accuracy"]["value"],1)
        self.assertAlmostEqual(result["calibration"]["brier"],.25)
        self.assertEqual(result["auc"],{"roc_auc":1.0,"pr_auc":1.0})

    def test_exact_mcnemar_known_b_c(self):
        self.assertEqual(score.exact_mcnemar(1,3),.625)
        self.assertEqual(score.exact_mcnemar(0,0),1.0)

    def test_threshold_selection(self):
        rows=[self.row("a","censor",.55,split="dev",category="deity"),
              self.row("b","keep",.45,split="dev",category="profanity-mild"),
              self.row("c","censor",.55,split="dev",category="profanity-strong"),
              self.row("d","keep",.45,split="dev",category="slur-ambiguous")]
        self.assertEqual(score.choose(rows),.5)

    def test_comparison_gates_use_stratified_macro_and_scoped_false_keep(self):
        baseline=[]
        candidate=[]
        counts={"deity":1,"profanity-mild":3,"profanity-strong":4,"slur-ambiguous":1}
        for category,count in counts.items():
            for position in range(count):
                item=f"{category}-{position}"
                baseline.append(self.row(item,"censor",.9,category=category))
                candidate.append(self.row(
                    item,"censor",.1 if position==0 else .9,category=category
                ))
        result=score.comparisons(
            candidate,baseline,
            {"p95_latency_s":.8,"peak_working_set_gb":2.0},.5,.5
        )
        macro=result["macro_accuracy_difference_model_minus_baseline"]
        micro=result["micro_accuracy_difference_model_minus_baseline"]
        self.assertAlmostEqual(macro["estimate"],(-1-1/3-1/4-1)/4)
        self.assertAlmostEqual(micro["estimate"],-4/9)
        self.assertNotEqual(macro["estimate"],micro["estimate"])
        self.assertEqual(macro["method"],"paired bootstrap, category-stratified item resampling")
        self.assertEqual(macro["seed"],20261203)
        self.assertEqual(macro["resamples"],10000)
        fk=result["false_keep_scope"]
        self.assertEqual(fk["categories"],["deity","profanity-mild","profanity-strong"])
        self.assertEqual((fk["candidate"]["false_keeps"],fk["candidate"]["censor_items_in_scope"]),(3,8))
        self.assertEqual((fk["baseline"]["false_keeps"],fk["baseline"]["censor_items_in_scope"]),(0,8))
        self.assertEqual(
            fk["difference_candidate_minus_baseline"]["one_sided_95_upper_bound"]["label"],
            "one-sided 95% upper bound (95th percentile)",
        )

    def test_test_scoring_refuses_without_threshold_file(self):
        with tempfile.TemporaryDirectory() as td:
            corpus=Path(td)/"corpus.jsonl"
            results=Path(td)/"result.jsonl"
            corpus.write_text(json.dumps({"id":"item","split":"test","category":"deity","label":"censor","subtype":"literal","difficulty":"easy","underdetermined":False})+"\n",encoding="utf8")
            obj=self.row("item","censor",.9)
            results.write_text(json.dumps(obj)+"\n",encoding="utf8")
            run=subprocess.run([sys.executable,str(Path(score.__file__)),"--results",f"m={results}","--corpus",str(corpus),"--split","test","--out",str(Path(td)/"r.md")],capture_output=True,text=True)
            self.assertEqual(run.returncode,2)
            self.assertIn("TEST scoring refused",run.stderr)

    def test_test_scoring_refuses_missing_model_threshold(self):
        with tempfile.TemporaryDirectory() as td:
            corpus=Path(td)/"corpus.jsonl"
            results=Path(td)/"result.jsonl"
            threshold=Path(td)/"thresholds.json"
            corpus.write_text(json.dumps({"id":"item","split":"test","category":"deity","label":"censor","subtype":"literal","difficulty":"easy","underdetermined":False})+"\n",encoding="utf8")
            results.write_text(json.dumps(self.row("item","censor",.9))+"\n",encoding="utf8")
            threshold.write_text(json.dumps({}),encoding="utf8")
            run=subprocess.run([sys.executable,str(Path(score.__file__)),"--results",f"m={results}","--corpus",str(corpus),"--split","test","--threshold-file",str(threshold),"--out",str(Path(td)/"r.md")],capture_output=True,text=True)
            self.assertEqual(run.returncode,2)
            self.assertIn("no threshold for m",run.stderr)

    def test_test_scoring_refuses_missing_baseline_threshold(self):
        with tempfile.TemporaryDirectory() as td:
            corpus=Path(td)/"corpus.jsonl"
            candidate=Path(td)/"candidate.jsonl"
            baseline=Path(td)/"baseline.jsonl"
            threshold=Path(td)/"thresholds.json"
            corpus.write_text(json.dumps({"id":"item","split":"test","category":"deity","label":"censor","subtype":"literal","difficulty":"easy","underdetermined":False})+"\n",encoding="utf8")
            candidate.write_text(json.dumps(self.row("item","censor",.9))+"\n",encoding="utf8")
            baseline.write_text(json.dumps(self.row("item","censor",.9))+"\n",encoding="utf8")
            threshold.write_text(json.dumps({"m":.5}),encoding="utf8")
            run=subprocess.run([sys.executable,str(Path(score.__file__)),"--results",f"m={candidate}","--results",f"phi4mini={baseline}","--corpus",str(corpus),"--split","test","--threshold-file",str(threshold),"--baseline","phi4mini","--out",str(Path(td)/"r.md")],capture_output=True,text=True)
            self.assertEqual(run.returncode,2)
            self.assertIn("no threshold for phi4mini",run.stderr)

    def test_threshold_file_is_selected_from_dev(self):
        with tempfile.TemporaryDirectory() as td:
            corpus=Path(td)/"corpus.jsonl"
            results=Path(td)/"result.jsonl"
            threshold=Path(td)/"thresholds.json"
            corpus.write_text(json.dumps({"id":"a","split":"dev","category":"deity","label":"censor","subtype":"literal","underdetermined":False})+"\n",encoding="utf8")
            results.write_text(json.dumps(self.row("a","censor",.8,split="dev"))+"\n",encoding="utf8")
            run=subprocess.run([sys.executable,str(Path(score.__file__)),"--results",f"m={results}","--corpus",str(corpus),"--split","dev","--choose-threshold","--threshold-file",str(threshold)],capture_output=True,text=True)
            self.assertEqual(run.returncode,0,run.stderr)
            self.assertEqual(json.loads(threshold.read_text(encoding="utf8")),{"m":.5})


if __name__=="__main__":
    unittest.main()
