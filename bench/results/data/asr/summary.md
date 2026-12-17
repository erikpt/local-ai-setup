
WER % (batch-1 pass; corpus-level per set)
| set | fluid-bf16 | fluid | nemotron-1120ms | nemotron-pad1s | nemotron | qwen | whisper |
|---|---:|---:|---:|---:|---:|---:|---:|
| ls_clean | 1.76 | 1.79 | 3.07 | 3.35 | 3.47 | 1.76 | 1.81 |
| ls_other | 3.95 | 4.02 | 7.79 | 9.23 | 9.26 | 3.59 | 4.87 |
| ami | 11.16 | 11.1 | 15.36 | 15.3 | 17.93 | 11.23 | 16.41 |
| earnings22 | 9.7 | 9.65 | 12.88 | 11.6 | 13.22 | 9.25 | 11.09 |
| voxpopuli | 6.94 | 6.94 | 8.25 | 8.4 | 8.8 | 6.15 | 12.11 |
| urgent2024 | 9.53 | 9.5 | 17.41 | 18.27 | 19.08 | 8.96 | 13.09 |
| fleurs_de | 3.64 | 3.64 | 8.85 | 9.09 | 9.09 | 3.17 | 3.88 |
| fleurs_fr | 5.38 | 5.35 | 11.31 | 12.25 | 12.29 | 4.99 | 6.32 |
| fleurs_es | 3.44 | 3.48 | 6.25 | 6.49 | 6.49 | 2.97 | 3.24 |
| longform_earnings22 | 20.94 | 20.91 | 25.83 | - | 26.8 | 23.64 | 22.88 |
| **avg English (6)** | 7.17 | 7.17 | 10.79 | 11.03 | 11.96 | 6.82 | 9.9 |
| **avg FLEURS de/fr/es** | 4.15 | 4.16 | 8.8 | 9.28 | 9.29 | 3.71 | 4.48 |

WER % batched pass (should match batch-1 closely)
| set | fluid-bf16 | fluid | nemotron-1120ms | nemotron-pad1s | nemotron | qwen | whisper |
|---|---:|---:|---:|---:|---:|---:|---:|
| ls_clean | 1.76 | 1.79 | 3.07 | 3.35 | 3.4 | 1.76 | 1.81 |
| ls_other | 3.95 | 3.99 | 7.79 | 9.17 | 9.1 | 3.8 | 4.81 |
| ami | 10.97 | 10.97 | 14.97 | 14.97 | 16.87 | 11.49 | 16.48 |
| earnings22 | 9.65 | 9.59 | 12.82 | 11.66 | 13.33 | 9.11 | 11.04 |
| voxpopuli | 6.94 | 6.91 | 8.19 | 8.4 | 8.4 | 6.15 | 12.09 |
| urgent2024 | 9.5 | 9.42 | 17.33 | 18.35 | 18.78 | 8.77 | 13.09 |
| fleurs_de | 3.64 | 3.64 | 8.85 | 9.04 | 9.04 | 3.17 | 3.88 |
| fleurs_fr | 5.42 | 5.38 | 11.31 | 12.25 | 12.25 | 4.99 | 6.32 |
| fleurs_es | 3.44 | 3.52 | 6.25 | 6.49 | 6.49 | 3.05 | 3.24 |

Speed / memory
| tag | precision | RTFx bs1 (all short sets) | RTFx batched (bs) | 5 s latency ms (median) | long-form RTFx | weights MiB | peak alloc MiB | nvidia-smi peak MiB | cold load s |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| fluid-bf16 | bf16 autocast (fp32 weights) | 151 | 1718 (16) | 47.8 | 561.3 | 2442 | 6344 | 10204 | 21.56 |
| fluid | fp32 weights, TF32 matmul (NeMo default) | 179 | 1465 (16) | 41.6 | 506.4 | 2442 | 10079 | 16862 | 19.34 |
| nemotron-1120ms | fp32 weights, TF32 matmul (NeMo cache-aware streaming default) | 32 | 657 (64) | 160.5 | 32.6 | 2476 | 3893 | 5282 | 37.36 |
| nemotron-pad1s | fp32 weights, TF32 matmul (NeMo cache-aware streaming default) | 9 | 262 (64) | 512.6 | - | 2476 | 3826 | 4522 | 37.31 |
| nemotron | fp32 weights, TF32 matmul (NeMo cache-aware streaming default) | 10 | 288 (64) | 500.1 | 9.7 | 2476 | 3822 | 4522 | 37.76 |
| qwen | bf16 | 12 | 233 (64) | 396.3 | 14.7 | 3888 | 16001 | 20628 | 4.51 |
| whisper | fp16 | 75 | 258 (64) | 74.5 | 205.4 | 1544 | 4803 | 6388 | 2.88 |

Per-set RTFx (bs1 / batched):
  fluid-bf16: ls_clean 146.3/1718.1, ls_other 121.3/1546.0, ami 58.4/733.3, earnings22 137.5/1567.7, voxpopuli 181.7/2030.5, urgent2024 138.3/1762.0, fleurs_de 237.8/2072.4, fleurs_fr 203.9/2024.0, fleurs_es 234.8/2266.1
  fluid: ls_clean 170.1/1469.6, ls_other 143.7/1452.2, ami 69.8/815.3, earnings22 162.7/1357.9, voxpopuli 214.0/1621.7, urgent2024 163.7/1583.3, fleurs_de 281.2/1569.1, fleurs_fr 242.0/1530.3, fleurs_es 275.2/1641.3
  nemotron-1120ms: ls_clean 32.1/597.1, ls_other 31.7/652.1, ami 28.4/509.5, earnings22 31.8/587.7, voxpopuli 32.6/724.1, urgent2024 31.6/749.5, fleurs_de 33.1/649.5, fleurs_fr 32.5/672.7, fleurs_es 32.8/735.2
  nemotron-pad1s: ls_clean 8.6/243.4, ls_other 8.4/254.2, ami 6.9/196.1, earnings22 8.5/236.6, voxpopuli 8.9/296.0, urgent2024 8.8/307.9, fleurs_de 9.4/257.3, fleurs_fr 9.1/259.8, fleurs_es 9.2/280.2
  nemotron: ls_clean 10.0/269.4, ls_other 9.9/291.9, ami 9.6/248.4, earnings22 10.0/263.9, voxpopuli 10.1/318.9, urgent2024 10.0/338.8, fleurs_de 10.1/268.7, fleurs_fr 10.0/278.1, fleurs_es 10.1/300.1
  qwen: ls_clean 11.9/224.9, ls_other 11.6/225.6, ami 10.7/188.1, earnings22 12.8/244.8, voxpopuli 13.8/258.4, urgent2024 12.0/267.2, fleurs_de 12.2/217.1, fleurs_fr 9.8/197.9, fleurs_es 12.0/253.6
  whisper: ls_clean 73.7/247.5, ls_other 68.7/208.5, ami 49.2/98.7, earnings22 76.4/236.2, voxpopuli 87.9/313.3, urgent2024 73.8/239.9, fleurs_de 86.9/396.4, fleurs_fr 67.4/340.9, fleurs_es 82.8/395.1

Empty / runaway hypotheses (bs1):
  fluid-bf16: ls_clean 0/0, ls_other 0/0, ami 4/0, earnings22 2/0, voxpopuli 0/0, urgent2024 2/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
  fluid: ls_clean 0/0, ls_other 0/0, ami 4/0, earnings22 2/0, voxpopuli 0/0, urgent2024 1/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
  nemotron-1120ms: ls_clean 0/0, ls_other 0/0, ami 18/0, earnings22 4/0, voxpopuli 0/0, urgent2024 5/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
  nemotron-pad1s: ls_clean 0/0, ls_other 0/0, ami 19/0, earnings22 4/0, voxpopuli 0/0, urgent2024 8/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
  nemotron: ls_clean 0/0, ls_other 0/0, ami 30/0, earnings22 5/0, voxpopuli 0/0, urgent2024 8/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
  qwen: ls_clean 0/0, ls_other 0/0, ami 1/0, earnings22 1/0, voxpopuli 0/0, urgent2024 0/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
  whisper: ls_clean 0/0, ls_other 0/0, ami 2/0, earnings22 1/0, voxpopuli 0/0, urgent2024 0/0, fleurs_de 0/0, fleurs_fr 0/0, fleurs_es 0/0
