# CropGuard TFLite Model Placeholder

Place `cropguard_v1.tflite` (~8 MB) here after training.

## Model Details
- Architecture: MobileNetV2 (transfer learning)
- Input: 224×224 RGB image
- Output: 10-class softmax (disease labels)
- Training data: PlantVillage dataset (54K images)
- Target accuracy: ≥85%
- Confidence threshold: 70%

## Supported Diseases (MVP)
1. Healthy
2. Maize — Grey Leaf Spot
3. Maize — Northern Corn Leaf Blight
4. Maize — Common Rust
5. Maize — Fall Armyworm
6. Maize — Stalk Borer
7. Groundnuts — Early Leaf Spot
8. Groundnuts — Groundnut Rosette Virus
9. Cassava — Cassava Mosaic Disease
10. Cassava — Cassava Brown Streak
