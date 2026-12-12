# Casos de Uso, Preguntas y Propuesta de Impacto — IA Nutricional + Optimización de Carrito

Este documento recopila las preguntas y situaciones reales que la aplicación podría responder cruzando la base de datos de supermercados (tablas nutricionales, ingredientes, precios vigentes, stock, historial de cambios y detección de *fake fit*) con el perfil nutricional y de salud del usuario.

---

## 1. Preguntas y situaciones que respondería la app

### A. Perfil clínico + presupuesto (corazón de impacto)
- *"Tengo hipertensión y colesterol alto, presupuesto de $55.000 semanales para 1 persona: ármame una canasta real disponible hoy en Líder o Jumbo."*
- *"Tengo hipertensión, quiero 120 g de proteína al día y tengo $60.000 para la semana, ¿qué compro?"*
- *"Soy diabético tipo 2 y quiero bajar de peso sin pasar hambre: dame una lista de compras con baja carga glucémica, alta fibra y al menos 100 g de proteína al día."*
- *"En mi casa hay 4 personas: uno es celíaco, otro intolerante a la lactosa y tenemos $120.000 para la semana. ¿Qué compramos para no cocinar 3 comidas distintas?"*

### B. Reemplazo inteligente de carrito ("auditoría de tu compra")
- *"Este es el carrito que compro siempre (o mi boleta). ¿Qué 5 cambios puntuales me recomiendas para bajar un 40% el sodio y el azúcar sin gastar más plata?"*
- *"Me gustan estos snacks/yogures 'fit', ¿cuáles son realmente buenos y cuáles son 'fake fit' con azúcar escondida o poca proteína por caloría?"*

### C. Transparencia y defensa del consumidor (diferencial único con historial)
- *"¿Qué productos de mi lista habitual cambiaron de ingredientes, bajaron la proteína o achicaron el envase en los últimos 6 meses?"*
- *"¿Qué ofertas de esta semana en alimentos saludables son descuentos reales y cuáles son precios inflados?"*
- *"Muéstrame la forma más barata de llegar a 30 g de proteína real esta semana (comparado con huevo y pechuga de pollo)."*

### D. Etapas de vida y metas específicas
- *"Soy estudiante con $30.000 a la semana y solo tengo microondas/sartén: ármame una canasta nutricionalmente decente."*
- *"Adulto mayor con riesgo de sarcopenia (pérdida de masa muscular): alimentos blandos, fáciles de preparar, altos en proteína y bajos en sodio."*

---

## 2. ¿Cómo se cruza con recetas?

Para que la canasta sea accionable (y no solo una lista fría de ingredientes), el cruce con recetas se resuelve en dos etapas:

1. **MVP (sin mantener una gran base de recetas):**
   - El optimizador arma la canasta por **bloques funcionales** (proteínas base, carbohidratos complejos, legumbres, desayunos, colaciones, verduras/frutas) para asegurar que la compra sea *cocinable* y coherente.
   - El LLM genera un **plan semanal de comidas simples** usando exclusivamente los productos exactos del carrito (respetando tiempo disponible y equipamiento del usuario).
2. **Fase 2 (escala y reducción de desperdicio):**
   - Cruzar con un catálogo curado de **50 a 100 recetas chilenas cotidianas** validadas por nutricionista, ajustando cantidades exactas para minimizar el desperdicio de alimentos (*food waste*).

---

## 3. Propuesta de valor para postulación a proyectos / fondos

El proyecto destaca frente a soluciones genéricas de IA por combinar **activos de datos propios + optimización matemática + triple impacto medible**:

1. **Barrera técnica real:** base de datos propia con precios reales, stock, OCR nutricional, detección de *fake fit* y seguimiento histórico de *shrinkflation* / *skimpflation*.
2. **Triple impacto cuantificable:**
   - **Salud:** reducción porcentual de sodio, azúcares críticos y ultraprocesados por canasta.
   - **Bolsillo:** ahorro real en CLP cumpliendo los mismos objetivos nutricionales.
   - **Transparencia alimentaria:** observatorio automatizado de reformulaciones y calidad real en supermercados.
3. **Escalabilidad B2C y B2B:** aplicable tanto a consumidores finales como a aseguradoras/isapres, cajas de compensación, programas de bienestar laboral, nutricionistas y municipios.

### Puntos críticos a blindar para una postulación
- **Respaldo clínico/nutricional:** incorporar asesoría o alianza con nutricionista(s) para validar reglas de patologías y estándares mínimos.
- **Alimentos frescos:** complementar los productos envasados con tablas nutricionales de referencia (INTA / USDA) para frutas, verduras y productos a granel.
- **Piloto acotado:** partir demostrando resultados medibles en 2 o 3 perfiles prioritarios (ej. hipertensión, diabetes tipo 2 / resistencia a la insulina y déficit calórico con presupuesto acotado).
