"""Backtest de l'alerte de rupture anticipee (prevision de la demande vs stock + arrivages).

Usage :  python3 scripts/prevision_backtest.py [chemin/vers/data/seed]      (defaut : ./data/seed ; demande pandas et numpy :
         uv run --with pandas --with numpy scripts/prevision_backtest.py)

Question posee : au moment ou l'acheteur passe sa commande fournisseur (06 h, J - delai fournisseur),
pouvait-on voir que le produit serait en rupture le jour J ?
  - alerte "prevision" : stock + arrivages deja commandes - demande prevue jusqu'a J  <  90 % de la demande prevue de J
  - alerte "ERP seul"  : meme calcul avec uniquement les commandes clients deja saisies
Prevision : par client x produit, moyenne des 6 derniers memes jours de semaine (zeros compris) ;
une commande deja saisie pour le jour remplace la prevision de ce client.
Rupture reelle : au moins une ligne preparee a moins de 90 % de la quantite commandee.
"""
import json, os, sys, warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore")
D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "seed")
J = lambda n: json.load(open(os.path.join(D, n + ".json"), encoding="utf-8"))
paris = lambda s: pd.to_datetime(s, utc=True).dt.tz_convert("Europe/Paris").dt.tz_localize(None)
P = {p["id"]: p for p in J("products")}; S = {s["id"]: s for s in J("suppliers")}
rows = [dict(oid=o["id"], cid=o["clientId"], status=o["status"], dd=o["deliveryDate"], created=o["createdAt"],
             pid=l["productId"], qty=l["qty"], price=l["unitPrice"], prep=l.get("preparedQty"))
        for o in J("orders") for l in o["lines"]]
L = pd.DataFrame(rows); L["dd"] = pd.to_datetime(L.dd); L["cday"] = paris(L.created).dt.normalize()
L = L[L.status != "cancelled"]; L["short"] = L.prep.notna() & (L.prep < L.qty * 0.9)
M = pd.DataFrame(J("stockMovements")); M["at"] = paris(M["at"])
PO = pd.DataFrame([(p["expectedDate"], p["createdAt"], l["productId"], l["qty"]) for p in J("purchaseOrders") for l in p["lines"]],
                  columns=["exp", "created", "pid", "qty"])
PO["exp"] = pd.to_datetime(PO.exp); PO["cday"] = paris(PO.created).dt.normalize()
today = pd.Timestamp(J("meta")["today"])
days = pd.date_range(L.dd.min(), today - pd.Timedelta(days=1)); di = {d: i for i, d in enumerate(days)}; N = len(days)
cids = sorted(L.cid.unique()); ci = {c: i for i, c in enumerate(cids)}
H = L[L.dd < today]
early = np.zeros((N, len(cids)), bool)          # le client a deja une commande saisie >= 2 jours avant
for r in H[(H.dd - H.cday).dt.days >= 2].drop_duplicates("oid").itertuples(): early[di[r.dd], ci[r.cid]] = True
res = []
for pid, p in P.items():
    lead = S[p["mainSupplierId"]]["leadTimeDays"]; h = H[H.pid == pid]
    if len(h) < 200: continue
    q = np.zeros((N, len(cids))); known = np.zeros((N, len(cids)))
    for r in h.itertuples():
        q[di[r.dd], ci[r.cid]] += r.qty
        if (r.dd - r.cday).days >= 2: known[di[r.dd], ci[r.cid]] += r.qty
    E = np.zeros_like(q)
    for t in range(N):
        lags = [t - 7 * k for k in range(1, 7) if t - 7 * k >= 0]
        if len(lags) >= 3: E[t] = q[lags].mean(axis=0)
    act = q.sum(1); F_far = E.sum(1); F_near = np.where(early, known, E).sum(1); K_near = known.sum(1)
    m = M[M.productId == pid]
    stock = np.array([m[m["at"] < d + pd.Timedelta(hours=5)].qty.sum() for d in days])   # stock a 05 h, apres reception
    pp = PO[PO.pid == pid]; short = np.zeros(N, bool)
    for d in h[h.short].dd.unique(): short[di[pd.Timestamp(d)]] = True
    for Dt in range(60, N):
        if act[Dt] <= 0: continue
        T = Dt - lead
        inb = pp[(pp.exp > days[T]) & (pp.exp <= days[Dt]) & (pp.cday <= days[T])].qty.sum()
        use_f = act[T] + (F_near[T + 1] if lead >= 2 else 0) + F_far[T + 2:Dt].sum()
        use_k = act[T] + (K_near[T + 1] if lead >= 2 else 0)
        FD = F_near[Dt] if lead == 1 else F_far[Dt]; KD = K_near[Dt] if lead == 1 else 0
        pf = stock[T] + inb - use_f; pk = stock[T] + inb - use_k
        res.append(dict(sku=p["sku"], lead=lead, date=days[Dt], act=act[Dt], F=FD, short=short[Dt],
                        alerte_prevision=pf < 0.9 * FD, alerte_erp_seul=(pk < 0.9 * KD) if KD > 0 else pk < 0))
R = pd.DataFrame(res)
def rep(x, name):
    s = x.short.sum(); o = dict(perimetre=name, jours_produit=len(x), jours_rupture=int(s))
    for a in ["alerte_prevision", "alerte_erp_seul"]:
        hit = (x[a] & x.short).sum()
        o[a + "_rappel"] = round(hit / max(s, 1), 2); o[a + "_precision"] = round(hit / max(x[a].sum(), 1), 2); o[a + "_nb"] = int(x[a].sum())
    o["erreur_prevision_WAPE"] = round((x.F - x.act).abs().sum() / x.act.sum(), 2); o["biais"] = round((x.F - x.act).sum() / x.act.sum(), 2)
    return o
y = today - pd.Timedelta(days=365)
out = [rep(R, "tous produits, 3 ans"), rep(R[R.date >= y], "tous produits, 12 mois"), rep(R[R.lead >= 2], "delai J+2/J+3, 3 ans"),
       rep(R[(R.lead >= 2) & (R.date >= y)], "delai J+2/J+3, 12 mois"), rep(R[R.date.dt.month == 12], "decembre"),
       rep(R[(R.lead >= 2) & (R.date.dt.month != 12)], "delai J+2/J+3 hors decembre")]
out += [rep(R[R.sku == s], s) for s in ["BIC-PAV", "PLT-BRE", "BIC-CIV"]]
pd.set_option("display.width", 250); print(pd.DataFrame(out).to_string(index=False))
