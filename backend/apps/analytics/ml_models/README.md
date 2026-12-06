# CropGuard ML Models

## Setup

pip install tensorflow==2.13.0 numpy pillow scikit-learn

## Dataset

Download PlantVillage Dataset (Labeled) from Kaggle.
Place at: ~/PlantVillage Dataset (Labeled)/Color Images/
Required folders:

- Corn_(maize)__Cercospora_leaf_spot Gray_leaf_spot
- Corn_(maize)__Common_rust_
- Corn_(maize)__healthy
- Corn_(maize)__Northern_Leaf_Blight

## Training

Run from the repo root:
  python backend/apps/analytics/ml_models/train_cropguard.py

Output files are saved to:
  backend/apps/analytics/ml_models/output/

## Flutter Integration

Copy these files to mobile/ulimiconnect_field/assets/:

- output/cropguard_v1.tflite
- output/cropguard_labels.txt
- output/cropguard_advisories.json

## Model Architecture

MobileNetV2 transfer learning
Input: 224×224 RGB image
Output: 4-class softmax (maize diseases)
Confidence threshold: 0.70
