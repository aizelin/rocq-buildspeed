From Stdlib Require Import Arith Lia List.
Require Import Mini.Base.

Lemma right_sum : forall n m, double (n + m) = 2 * n + 2 * m.
Proof. intros; unfold double; lia. Qed.
