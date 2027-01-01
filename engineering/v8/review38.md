# R038 · Custody review

An independent reviewer ran fourteen local vault and custody tests at 83e8573df7f84f1e0f51b88ea06572eecb1f2849. They passed. A separate direct API test exposed a medium-severity failure at control/custody.py lines 92–103 and 110–144. After binding directory A, a caller opening B could bypass the optional binding call and invoke inherited reconciliation. This revoked A's key and recorded removal while leaving its ciphertext.

The transaction now rechecks an enrolled directory before every operation. A wrong-directory test checks that the image, authorization and revocation head are unchanged. All sixteen tests passed on Ubuntu, including the real split-custody restart and stale-store drill. Local enrollment assumes a trusted administrator. Automatic external head retention, independent custody and authenticated restore tooling remain open. Keep C.
