From Stdlib Require Import Arith Lia List ZArith.

Definition double (n : nat) := n + n.

Lemma double_add : forall a b, double (a + b) = double a + double b.
Proof. unfold double; intros; lia. Qed.

Lemma base_slow : Z.of_nat (fold_left Nat.add (seq 0 300) 0) = 44850%Z.
Proof. vm_compute; reflexivity. Qed.
