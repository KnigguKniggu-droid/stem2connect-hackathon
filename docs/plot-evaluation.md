# Visual plot audit evaluation

The Teachable Machine export was trained on 112 synthetic plots. A browser check matched the labels on all 48 separate synthetic charts.

The shipped export uses Google's MobileNetV2 0.35 checkpoint at 224 pixels. All 260 backbone tensors match Google's public checkpoint byte for byte. The three additional tensors form the team's trained plot classifier. [Google base checkpoint](https://storage.googleapis.com/teachable-machine-models/mobilenet_v2_weights_tf_dim_ordering_tf_kernels_0.35_224_no_top/model.json) · [Teachable Machine export documentation](https://teachablemachine.withgoogle.com/)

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

The review used the same browser preprocessing as the first panel check. All five papers license their content under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The next paired comparison will use these frozen images after the replacement model's training set has been checked for overlap. [Haarnoja et al.](https://proceedings.mlr.press/v80/haarnoja18b.html) · [Fujimoto et al.](https://proceedings.mlr.press/v80/fujimoto18a.html) · [Feng and Zhou](https://www.jmlr.org/papers/v25/22-1236.html) · [Zhang et al.](https://aclanthology.org/2024.acl-long.814/) · [Sanchez-Gonzalez et al.](https://proceedings.mlr.press/v119/sanchez-gonzalez20a.html)
