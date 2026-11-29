# Visual plot audit evaluation

The review build uses the original four-class Teachable Machine topology and its MobileNetV2 0.35 backbone at 224 pixels. The team left all 260 backbone tensors unchanged and fine-tuned the three dense classifier tensors locally. The browser uses a center-square crop, bilinear resize, and normalization to [−1, 1]. The advisory cutoff is 65%. [Google base checkpoint](https://storage.googleapis.com/teachable-machine-models/mobilenet_v2_weights_tf_dim_ordering_tf_kernels_0.35_224_no_top/model.json) · [Teachable Machine export documentation](https://teachablemachine.withgoogle.com/)

## Current review checkpoint

The fit used synthetic plots and 32 locally labeled panels from 12 papers. The team cropped and rasterized the panels, then made 96 additional views. The fit assigned uniform targets to 96 generated controls and 18 unsupported training panels from nine additional papers. The review checkpoint's `weights.bin` SHA-256 is `2702afda6ae6eb18d1c4b96d39ce73cae8ed27aae29122657716570d9dad27f0`.

The fresh comparison used 20 figures from papers excluded from training and prior checks. One reviewer assigned the labels before inference. The comparison used the same labels and controls for all three checkpoints. A top-label match counts the model's highest-scoring class at any confidence. A correctly labeled advisory requires a matching non-clean class and a score of at least 65%. Clean figures can meet the cutoff without an advisory. The Workbench displays **No confident pattern match** below 65%.

| Fresh paper-panel check | Original checkpoint | Generated-controls checkpoint | Current review checkpoint |
| --- | ---: | ---: | ---: |
| Correct top labels | 3/8 | 6/8 | 6/8 |
| Correct unstable top labels | 0/2 | 1/2 | 1/2 |
| Labeled panels at or above 65% | 6/8 | 5/8 | 6/8 |
| Wrong top labels at or above 65% | 4/8 | 1/8 | 2/8 |
| Correctly labeled advisories on non-clean panels | 2/6 | 2/6 | 2/6 |
| False advisories on clean panels | 2/2 | 0/2 | 0/2 |
| Advisories on unsupported panels | 10/12 | 3/12 | 0/12 |
| Unsupported panels at or above 65% | 10/12 | 3/12 | 0/12 |

| Regression check | Original checkpoint | Generated-controls checkpoint | Current review checkpoint |
| --- | ---: | ---: | ---: |
| Original synthetic top labels | 48/48 | 48/48 | 48/48 |
| Expanded synthetic top labels | 73/160 | 133/160 | 135/160 |
| Expanded synthetic advisories on unsupported panels | 43/48 | 5/48 | 8/48 |
| First paper-panel top labels | 5/8 | 5/8 | 5/8 |
| Second paper-panel top labels | 6/10 | 8/10 | 8/10 |
| Earlier blind batch top labels | 7/16 | 12/16 | 12/16 |
| Earlier blind batch advisories on unsupported panels | 3/4 | 2/4 | 0/4 |

The earlier blind batch now serves as a regression check. The current checkpoint called one of those four unsupported panels clean above the cutoff. The separate clutter diagnostic used 16 monotonic panels and two layouts without a data trace. The current checkpoint issued no unstable advisories on the monotonic panels and one false saturating advisory on the legend-only control. It also mislabeled one of two unstable panels in the fresh check. These measurements describe the tested figures. Check the source figure before drawing a scientific conclusion.

### Review data credits

The links identify the publisher editions used for local cropping, rasterization, and additional training views. The publisher PDFs in the unsupported training set identify [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). PMLR's standard publication agreement provides a public CC BY 4.0 license and requires attribution with a link to the PMLR paper. Authors retain copyright. The training and evaluation crops remain local. [PMLR publication agreement](https://proceedings.mlr.press/pmlr-license-agreement.html)

- Training, earlier paper set. [Metz et al.](https://proceedings.mlr.press/v97/metz19a.html) · [Prémont-Schwarz et al.](https://proceedings.mlr.press/v162/premont-schwarz22a.html) · [Mohtashami et al.](https://proceedings.mlr.press/v202/mohtashami23a.html) · [Liao et al.](https://proceedings.mlr.press/v242/liao24a.html) · [Wu et al.](https://proceedings.mlr.press/v238/wu24d.html)
- Training, added paper set. [Huang et al.](https://proceedings.mlr.press/v306/huang26bb.html) · [Sun et al.](https://jmlr.org/papers/v25/23-0137.html) · [Tan et al.](https://www.jmlr.org/papers/v26/24-0065.html) · [Wang et al.](https://www.jmlr.org/papers/v26/23-1691.html) · [Eschmann et al.](https://jmlr.org/papers/v25/24-0248.html) · [Zhu et al.](https://jmlr.org/papers/v25/24-0196.html) · [Lyle et al.](https://proceedings.mlr.press/v202/lyle23b.html)
- Training, unsupported publisher panels. [Applied Sciences](https://www.mdpi.com/2076-3417/15/16/8779) · [Geomatics](https://www.mdpi.com/2673-7418/6/5/111) · [JMLR 18-073](https://jmlr.org/papers/v26/18-073.html) · [JMLR 19-239](https://jmlr.org/papers/v21/19-239.html) · [JMLR 22-0493](https://jmlr.org/papers/v25/22-0493.html) · [JMLR 23-0547](https://jmlr.org/papers/v25/23-0547.html) · [JMLR 24-0352](https://jmlr.org/papers/v26/24-0352.html) · [JMLR 24-1584](https://jmlr.org/papers/v26/24-1584.html) · [JMLR 25-0514](https://jmlr.org/papers/v27/25-0514.html)
- Earlier blind check. [Doerr et al.](https://proceedings.mlr.press/v97/doerr19a.html) · [Lee et al.](https://proceedings.mlr.press/v119/lee20g.html) · [Poiani et al.](https://proceedings.mlr.press/v202/poiani23a.html) · [Bai et al.](https://proceedings.mlr.press/v306/bai26o.html) · [JMLR 17-650](https://jmlr.org/papers/v19/17-650.html) · [JMLR 20-081](https://jmlr.org/papers/v21/20-081.html) · [JMLR 22-0119](https://jmlr.org/papers/v24/22-0119.html) · [JMLR 22-1450](https://jmlr.org/papers/v24/22-1450.html) · [JMLR 23-0292](https://jmlr.org/papers/v26/23-0292.html) · [JMLR 23-1285](https://jmlr.org/papers/v25/23-1285.html) · [JMLR 24-0253](https://jmlr.org/papers/v26/24-0253.html) · [JMLR 24-0658](https://jmlr.org/papers/v26/24-0658.html) · [Mathematics 11(1), 71](https://www.mdpi.com/2227-7390/11/1/71)
- Fresh paper-panel check. [Mathematics](https://www.mdpi.com/2227-7390/10/22/4327) · [Wu et al.](https://proceedings.mlr.press/v247/wu24b.html) · [JMLR 16-142](https://jmlr.org/papers/v18/16-142.html) · [JMLR 19-236](https://jmlr.org/papers/v20/19-236.html) · [JMLR 22-1149](https://jmlr.org/papers/v24/22-1149.html) · [JMLR 23-0383](https://jmlr.org/papers/v25/23-0383.html) · [JMLR 23-1612](https://jmlr.org/papers/v25/23-1612.html) · [JMLR 24-0043](https://jmlr.org/papers/v26/24-0043.html) · [JMLR 18-700](https://jmlr.org/papers/v20/18-700.html) · [JMLR 22-0667](https://jmlr.org/papers/v25/22-0667.html) · [Land 12(2), 500](https://www.mdpi.com/2073-445X/12/2/500) · [Land 15(11), 2162](https://www.mdpi.com/2073-445X/15/11/2162) · [Remote Sensing](https://www.mdpi.com/2072-4292/11/5/503)

## Original checkpoint baseline

The original Teachable Machine export was trained on 112 synthetic plots. A browser check matched the labels on all 48 separate synthetic charts. The following paper-panel results describe that original checkpoint.

An independent check of the same export matched five of eight preassigned labels on selected panels from four papers. One reviewer froze the labels before inference. Two additional panels probed mixed curves and a 3D surface. At the workbench's 65% cutoff, the model flagged three of six non-clean panels, one of two clean panels, and the 3D probe. These measurements apply to this small, clustered sample. Use the tags as visual cues and review the source before making scientific conclusions.

| Preassigned class | Top label matches | Panels flagged |
| --- | ---: | ---: |
| Diverging / Unstable Curve | 0/2 | 2/2 |
| High-Variance / Noisy Error Bars | 2/2 | 0/2 |
| Saturating / Diminishing Returns | 2/2 | 1/2 |
| Clean Monotonic Convergence | 1/2 | 1/2 |

The second check used the shipped TensorFlow.js model with the app's center-square crop, 224 × 224 bilinear resize, and normalization to [−1, 1]. The local crops came from papers under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

- D’Eramo et al. used Gaussian approximation for Q-learning. The check used Figures 13, 15 and 16. [Publisher paper](https://jmlr.org/papers/v22/20-633.html)
- Nakhodnov et al. examined quadratic-loss dynamics. The check used Figure 15. [Publisher paper and license](https://link.springer.com/article/10.1134/S1064562422060187)
- Luis et al. studied value-distributional reinforcement learning. The check used Figures 6, 10 and 14. [Publisher paper](https://jmlr.org/papers/v25/23-0913.html)
- Mohamed et al. studied a wavelet-network optimization method. The check used Figures 2 and 7. [Publisher paper and license](https://www.mdpi.com/2227-7390/14/12/2078)

## Second real-paper panel check

Two reviewers labeled 16 selected panels independently before inference. They agreed on a supported class for 10 panels across four papers. They kept the remaining six panels unscored. The shipped model matched six of the 10 agreed labels. At the app's 65% cutoff it flagged six of seven non-clean panels and zero of three clean panels.

| Agreed class | Top label matches | Panels flagged |
| --- | ---: | ---: |
| Diverging / Unstable Curve | 0/2 | 2/2 |
| High-Variance / Noisy Error Bars | 3/3 | 3/3 |
| Saturating / Diminishing Returns | 1/2 | 1/2 |
| Clean Monotonic Convergence | 2/3 | 0/3 |

The model called both unstable curves high variance. An unscored bar chart also triggered the high-variance flag at 99.7%. The flags can help a reader find a panel to inspect. The measured scope is classifier behavior on these selected panels.

The review used the same browser preprocessing as the first panel check. The paired checkpoint check reused the frozen local crops after keeping all five papers outside training. PMLR's standard agreement provides the public license for its published articles and preserves author copyright. [PMLR publication agreement](https://proceedings.mlr.press/pmlr-license-agreement.html) · [Haarnoja et al.](https://proceedings.mlr.press/v80/haarnoja18b.html) · [Fujimoto et al.](https://proceedings.mlr.press/v80/fujimoto18a.html) · [Feng and Zhou](https://www.jmlr.org/papers/v25/22-1236.html) · [Zhang et al.](https://aclanthology.org/2024.acl-long.814/) · [Sanchez-Gonzalez et al.](https://proceedings.mlr.press/v119/sanchez-gonzalez20a.html)
