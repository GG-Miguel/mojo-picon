// The 14 allergens of Regulation (EU) 1169/2011, as the API names them, with their Spanish label.
export const ALLERGENS: [string, string][] = [
  ['gluten', 'Gluten'],
  ['milk', 'Leche'],
  ['eggs', 'Huevo'],
  ['fish', 'Pescado'],
  ['crustaceans', 'Crustáceos'],
  ['molluscs', 'Moluscos'],
  ['peanuts', 'Cacahuete'],
  ['tree_nuts', 'Frutos de cáscara'],
  ['soy', 'Soja'],
  ['sesame', 'Sésamo'],
  ['celery', 'Apio'],
  ['mustard', 'Mostaza'],
  ['sulphites', 'Sulfitos'],
  ['lupin', 'Altramuz'],
]

export const allergenLabel = (id: string) => ALLERGENS.find(([key]) => key === id)?.[1] ?? id
