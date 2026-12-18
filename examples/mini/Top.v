From Stdlib Require Import Arith Lia List.
Require Import Mini.Base Mini.Left Mini.Right.

Lemma top : forall n, double (double n) = 4 * n.
Proof. intro n; rewrite left_sum, left_sum; lia. Qed.
