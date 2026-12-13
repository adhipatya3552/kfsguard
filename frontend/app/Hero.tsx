"use client";
import { useRef } from "react";
import type { Translate } from "./language";
import Icon from "./Icon";

export default function Hero({ onCompare, comparing, onSample, loading, busy, t }: {
  onCompare: () => void; comparing: boolean; onSample: () => void; loading: boolean; busy: boolean; t: Translate;
}) {
  const stage = useRef<HTMLDivElement>(null);

  return (
    <header className="hero" onPointerMove={e => {
      if (e.pointerType !== "mouse" || !stage.current) return;
      const bounds = e.currentTarget.getBoundingClientRect();
      stage.current.style.setProperty("--ry", `${(e.clientX - bounds.left) / bounds.width * 16 - 8}deg`);
      stage.current.style.setProperty("--rx", `${6 - (e.clientY - bounds.top) / bounds.height * 12}deg`);
    }} onPointerLeave={() => {
      stage.current?.style.removeProperty("--rx");
      stage.current?.style.removeProperty("--ry");
    }}>
      <div className="starlight" aria-hidden="true" />
      <div className="container hero-inner">
        <div className="intro">
          <div className="eyebrow"><Icon name="shield" /> {t("Independent loan check", "लोन की स्वतंत्र जाँच")}</div>
          <h1>{t("The rate says 18%.", "ब्याज दर 18%।")}<br />{t("You pay ", "असली लागत ")}<em>24.48%</em></h1>
          <p className="lede">{t("An upfront fee can change the cost of a loan. Check your Key Facts Statement (KFS) to see the annual percentage rate you actually pay.", "शुरुआत में कटने वाली फ़ीस लोन की लागत बढ़ा सकती है। अपने लोन का मुख्य तथ्य विवरण (KFS) जाँचें और शुल्क सहित वार्षिक दर (APR) जानें।")}</p>
          <div className="cta-row">
            <a className="btn primary" href="#workbench">{t("Check a loan", "लोन जाँचें")} <Icon name="down" /></a>
            <button className="btn secondary" onClick={onSample} disabled={loading || comparing}>
              <Icon name="play" />{loading ? t("Processing…", "जाँच जारी है…") : t("Try a sample", "नमूना आज़माएँ")}</button>
          </div>
          <button className="compare-link" onClick={onCompare} disabled={comparing || busy}>
            <Icon name="compare" />{comparing ? t("Comparing…", "तुलना जारी है…") : t("Compare two offers", "दोनों ऑफ़र की तुलना करें")}</button>
        </div>
        <div className="stage" ref={stage} role="img" aria-label={t("Synthetic Offer A. An 18% interest rate with a ₹3,000 deduction on ₹50,000 results in 24.48% APR.", "नमूना A। ₹50,000 के लोन पर 18% ब्याज और ₹3,000 की कटौती से APR 24.48% है।")}>
          <div className="stack" aria-hidden="true">
            <div className="sheet back" />
            <div className="sheet front">
              <div className="doc-head"><span><Icon name="bank" /> {t("Key Facts Statement", "मुख्य तथ्य विवरण")}</span><small>{t("Sample A", "नमूना A")}</small></div>
              <div className="row"><span>{t("Sanctioned amount", "स्वीकृत राशि")}</span><b>₹50,000</b></div>
              <div className="row fee"><span>{t("Processing fee", "प्रोसेसिंग फ़ीस")}</span><b>− ₹3,000</b></div>
              <div className="row"><span>{t("Net received", "हाथ में मिली राशि")}</span><b>₹47,000</b></div>
              <div className="row"><span>{t("Monthly EMI", "मासिक किस्त")}</span><b>₹2,496.21 × 24</b></div>
              <div className="row rate"><span>{t("Interest rate", "ब्याज दर")}</span><b>{t("18% p.a.", "18% वार्षिक")}</b></div>
              <div className="fine"><i/><i/><i/></div>
              <div className="barcode" />
            </div>
            <div className="ticket">
              <div>{t("Calculated APR", "गणना से मिला APR")}<strong>24.48%</strong></div>
              <span><Icon name="trend" />{t("+6.48 pp", "+6.48 अंक")}</span>
            </div>
          </div>
        </div>
      </div>
    </header>
  );
}
