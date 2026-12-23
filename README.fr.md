<div align="center">

# rocq-buildspeed

**Français** · [English](README.md)

**Où passe le temps d'un build Rocq, et qu'est-ce qui l'accélérerait ?**<br/>
Les réponses viennent des fichiers de temps d'un build déjà fait.

[![CI](https://github.com/aizelin/rocq-buildspeed/actions/workflows/ci.yml/badge.svg)](https://github.com/aizelin/rocq-buildspeed/actions/workflows/ci.yml)
[![Licence : Apache-2.0](https://img.shields.io/badge/licence-Apache--2.0-blue)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-283272)](pyproject.toml)
![Dépendances Python : aucune](https://img.shields.io/badge/d%C3%A9pendances%20Python-aucune-2e7d32)

[En bref](#en-bref) · [Installation](#installation) · [Démarrage rapide](#démarrage-rapide) · [`rocqchk` en parallèle](#rocqchk-en-parallèle) · [Mesurer le SMT sur votre machine](#mesurer-le-smt-sur-votre-machine) · [Limites](#limites) · [Tests](#tests) · [Contribuer](#contribuer)

</div>

---

## En bref

| Outil | Ce qu'il fait |
|---|---|
| `rocq-buildspeed report` | À partir des temps par phrase d'un build antérieur : travail total, chemin critique, part du temps dans les preuves `Qed`, estimation du gain de `-vos`, simulation de `make -jN`, phrases les plus lentes. Ne compile rien. |
| `scripts/rocqchk-par.sh` | Lance `rocqchk` (le vérificateur indépendant) sur plusieurs bibliothèques à la fois, la plus grosse d'abord, dans un budget de mémoire. Même sortie et même code de retour qu'une boucle séquentielle. |
| `scripts/smt-scaling.sh` | Mesure, sur votre propre charge, ce qu'apportent vraiment des cœurs et des threads SMT en plus (1, 2, 3 cœurs, 6 threads), pour régler `-jN` et le vérificateur parallèle sur des données. |

Bibliothèque standard de Python et scripts shell, rien d'autre.

<p align="center">
  <img alt="rocq-buildspeed lit les fichiers de temps et les dépendances d'une compilation Rocq passée, sans rien compiler, et donne le chemin critique, un make -jN simulé, une borne haute du gain avec -vos et les phrases les plus lentes ; deux scripts lancent rocqchk en parallèle et mesurent le gain des cœurs" src="docs/img/how-it-works.fr.svg" width="640">
</p>

Sur le projet pour lequel il a été écrit (environ 150 modules), le chemin critique faisait 87 % du travail de la chaîne
principale : plus de 3 tâches en parallèle n'y servaient à rien. Le détail, et ce qui est mesuré ou seulement déduit :
[docs/findings.md](docs/findings.md) (en anglais).

## Installation

```sh
python -m pip install .        # installe la commande `rocq-buildspeed`
```

ou lancez directement `python rocq_buildspeed.py`. Python 3.9 ou plus récent, sans dépendance. Les scripts demandent
`bash` ; `smt-scaling.sh` demande aussi `taskset` (Linux) et `bc`.

## Démarrage rapide

Compilez une fois avec les fichiers de temps (`M.time` à côté de `M.v`) et gardez la liste des dépendances :

```sh
rocq dep -Q . Mini *.v > deps.mk
rocq c -Q . Mini -time-file Base.time Base.v      # pour chaque module
rocq-buildspeed report . --cores 2 -j 1,2,4
```

`examples/mini` contient un projet de quatre modules avec de vrais fichiers de temps.
`rocq-buildspeed report examples/mini --cores 2 -j 1,2,4` affiche :

```text
modules: 4   total work: 7.9 s
time by proof terminator: Qed 7 s (83.8 %) ; other 1 s (16.2 %)

critical path: 7.5 s over 3 modules (96 % of the work)
  largest on the path: Left:7 Base:1 Top:0
with -vos (proofs ended by Qed skipped; upper bound):
  work 1.3 s (-83.8 %), critical path 1.0 s
  still slow under -vos on its path: Top:0 Base:0 Right:0

make -jN (list scheduling, longest remaining path first):
      N     normal (s)      with -vos    lower bound
      1            7.9            1.3            7.9
      2            7.5            1.0            7.5
      4            7.5            1.0            7.5
  -j2 -> -j4 gains less than 2 %: the build is bounded by its critical path past -j2.

slowest sentences (seconds, module, characters, terminator of the enclosing proof, sentence << statement):
      3.5 s  Left                     270-274  Qed      Qed.  <<  Lemma left_slow : Z.of_nat (fold_left Nat.add (seq 0 1000) 0) = 499500%Z. Proof. vm_comput
      2.7 s  Left                     245-269  Qed      vm_compute; reflexivity.  <<  Lemma left_slow : Z.of_nat (fold_left Nat.add (seq 0 1000) 0) = 499500%Z. Proof. vm_comput
      0.3 s  Base                     0-49  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List ZArith. Definition double (n : nat) := n + n.
      0.3 s  Left                     0-49  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List ZArith. Require Import Mini.Base. Lemma left_su
      0.3 s  Top                      0-42  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base Mini.Left Mini.Right.
      0.2 s  Right                    0-42  other    From Stdlib Require Import Ari...  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base. Lemma right_sum : fo
      0.2 s  Base                     304-308  Qed      Qed.  <<  Lemma base_slow : Z.of_nat (fold_left Nat.add (seq 0 300) 0) = 44850%Z. Proof. vm_compute;
      0.1 s  Base                     279-303  Qed      vm_compute; reflexivity.  <<  Lemma base_slow : Z.of_nat (fold_left Nat.add (seq 0 300) 0) = 44850%Z. Proof. vm_compute;
      0.1 s  Right                    43-68  other    Require Import Mini.Base.  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base. Lemma right_sum : fo
      0.1 s  Top                      43-89  other    Require Import Mini.Base Mini....  <<  From Stdlib Require Import Arith Lia List. Require Import Mini.Base Mini.Left Mini.Right.
      0.0 s  Right                    139-166  Qed      intros; unfold double; lia.  <<  Lemma right_sum : forall n m, double (n + m) = 2 * n + 2 * m. Proof. intros; unfold double
      0.0 s  Left                     164-237  other    Lemma left_slow : Z.of_nat (fo...  <<  Lemma left_sum : forall n, double n = 2 * n. Proof. intro n; unfold double; lia. Qed. Lem
```

Lecture : le chemin critique est presque tout le travail, donc des tâches en plus n'aident pas (`-j2 -> -j4` ne gagne
rien) ; 84 % du temps est dans des preuves finies par `Qed`, que `-vos` sauterait ; les phrases les plus lentes
désignent les preuves à accélérer.

Options de `report` : `--deps FILE` (par défaut `deps.mk`, `.depend` ou `.Makefile.rocq.d` dans le dossier), `--top N`,
`-j LIST`, `--cores N` et `--smt-gain G` (modélise N cœurs à deux threads ; gain par défaut de 1,15 par second thread),
`--json`.

## `rocqchk` en parallèle

```sh
scripts/rocqchk-par.sh --out logs -j auto \
    -Q deps/coqutil/src/coqutil coqutil \
    --lib coqutil=deps/coqutil/src/coqutil:coqutil \
    --lib mylib=build/mylib:MyLib
```

Un `NAME.log`, un `NAME.rc` et un `NAME.axioms` par bibliothèque, et un `summary.txt` dans l'ordre de la ligne de
commande. `-j auto` vaut min(bibliothèques, cœurs physiques - 1). Une bibliothèque ne démarre que si `MemAvailable` le
permet (`--mem-reserve-kb`), et au moins `--spacing` secondes après la précédente. `scripts/rocqchk-par.sh --help`
donne toutes les options.

## Mesurer le SMT sur votre machine

```sh
scripts/smt-scaling.sh --cpus "2 4 6 3 5 7" --out scaling -- sh -c 'cd work && rocqchk -o -silent ... '
```

Prenez un vrai calcul à un seul thread, d'une minute ou plus : une boucle artificielle ne dit rien de votre charge.
Lancez-le sur une machine au repos, et ne prenez un passage unique que comme une indication.

## Limites

- Tous les chiffres de `report` sont tirés des temps d'un build antérieur : c'est un modèle, pas une mesure.
  L'ordonnanceur ignore la bande passante mémoire et les entrées-sorties.
- `-vos` saute les preuves `Qed`, l'estimation est donc une borne haute ; il ne produit pas non plus de `.vo` que
  `rocqchk` puisse vérifier.
- `report` demande la sortie de `-time-file` (format de Rocq 9.x `Chars A - B [text] S secs`) et les sources à côté,
  pour distinguer les fins de preuve.
- Le classement des phrases est textuel (commentaires retirés ; `Qed`, `Defined`, `Admitted`, `Abort` et `Save`
  reconnus) : un style de preuve inhabituel peut être mal classé. Les modules dont les positions ne concordent pas sont
  signalés par un avertissement.
- Le script de vérification ne sait pas quelles bibliothèques dépendent les unes des autres : donnez-lui des
  bibliothèques vérifiables séparément (chacune est chargée avec tous les chemins `-Q` et `-R`).

## Tests

```sh
python -m unittest -v tests.test_rocq_buildspeed
python3 -m unittest -v tests.test_rocqchk_par     # bash, sans Rocq (faux vérificateur)
```

## Voir aussi

[rocq-ledger](https://github.com/aizelin/rocq-ledger) évite les recompilations inutiles, et
[qed-bisect](https://github.com/aizelin/qed-bisect) trouve l'étape de preuve qui rend un `Qed` lent.

## Contribuer

Rapports de bogue, cas de test et correctifs sont les bienvenus, en français ou en anglais : voir
[CONTRIBUTING.md](CONTRIBUTING.md) et le [code de conduite](CODE_OF_CONDUCT.md). Les problèmes de sécurité se signalent
en privé, comme indiqué dans [SECURITY.md](SECURITY.md).

## Citation

Pour citer cet outil dans un travail universitaire, utilisez les métadonnées de [CITATION.cff](CITATION.cff).

## Licence

Sous [licence Apache 2.0](LICENSE). Voir [NOTICE](NOTICE).
