export function Methodology() {
  return <section className="panel prose">
    <h2>Metodología experimental</h2>
    <p>El modelo clasifica la presencia anual de al menos un evento NOAA relacionado con inundaciones. La etiqueta incluye inundaciones, lluvia fuerte, huracanes y marejadas según el diccionario; no corresponde exclusivamente a inundaciones.</p>
    <p>El entrenamiento (en Colab o desde la página Entrenamiento, con el mismo código en <code>ml/src</code>) compara una referencia constante, regresión logística y árboles potenciados. Entrena con años objetivo 2005–2022, selecciona por Brier en 2023, evalúa en 2024–2025 y después reentrena con etiquetas hasta 2025. Las métricas históricas pertenecen al modelo anterior al reentrenamiento.</p>
    <p>La predicción de 2027 usa antecedentes hasta 2025 con un desfase de dos años mantenido en el entrenamiento. Cada ejemplo usa solo el año base y los dos anteriores; la imputación y el escalado se ajustan dentro del conjunto de entrenamiento para evitar fuga de información. Los datos son una instantánea revisada en agosto de 2026: no reproduce exactamente la disponibilidad de publicaciones históricas.</p>
    <p>La cobertura está condicionada a registros NOAA disponibles. Un año ausente no se interpreta como cero eventos. Las probabilidades no tienen calibración adicional y son experimentales, no un pronóstico meteorológico operativo.</p>
    <p>Los reclamos NFIP no equivalen a todos los eventos reales. El historial muestra conteos NOAA, no reclamos ni porcentajes. El modo demostración, si se activa explícitamente, continúa usando ejemplos ficticios.</p>

    <h3>Métricas y cómo interpretarlas</h3>
    <ul>
      <li><strong>Precisión</strong>: de los condados-año marcados “con evento”, cuántos lo tuvieron. <strong>Recall</strong>: de los que tuvieron evento, cuántos se detectaron. <strong>F1</strong>: media armónica de ambas. Dependen del umbral (0.5), que no está ajustado al costo real de cada error.</li>
      <li><strong>ROC-AUC</strong> y <strong>precisión promedio</strong> resumen la capacidad de ordenar condados por riesgo sin fijar umbral. <strong>Brier</strong> mide el error de las probabilidades (menor es mejor) y es la métrica de selección.</li>
      <li>Como más de la mitad de los condados-año observados tiene al menos un evento, un clasificador que siempre diga “sí” obtiene F1 alto. Por eso todo resultado se compara con la referencia constante.</li>
      <li>Los coeficientes de la regresión logística indican asociación con el resultado, no causalidad.</li>
    </ul>

    <h3>Ética y limitaciones</h3>
    <ul>
      <li><strong>Uso previsto.</strong> Herramienta académica para explorar patrones históricos. No debe usarse para fijar primas, negar coberturas, decidir evacuaciones ni sustituir avisos oficiales del Servicio Meteorológico Nacional o de FEMA.</li>
      <li><strong>Sesgo de cobertura y de reporte.</strong> NOAA registra más eventos donde hay más población, estaciones y observadores; los reclamos NFIP existen solo donde hay pólizas, que se concentran en zonas con hipotecas reguladas y mayor ingreso. Un condado rural o de bajos ingresos puede aparecer con “menos riesgo” por tener menos registros, no por estar más seguro.</li>
      <li><strong>Equidad.</strong> Si estas probabilidades se usaran en seguros podrían encarecer la protección en comunidades ya vulnerables o, al contrario, ocultar su riesgo por falta de datos. Cualquier uso real requeriría evaluar el desempeño por estado, ruralidad e ingreso, y supervisión humana.</li>
      <li><strong>Errores con distinto costo.</strong> Un falso negativo (no anticipar un evento) puede dejar a una comunidad sin preparación; un falso positivo genera costos o alarma innecesaria. El umbral 0.5 es una convención académica, no una decisión de política pública.</li>
      <li><strong>Datos y privacidad.</strong> Se usan solo agregados públicos por condado y año; no hay datos personales. Los archivos originales no se modifican y cada importación respalda la base antes de escribir.</li>
      <li><strong>Transparencia.</strong> Se publican versión del modelo, fecha de corte, métricas desfavorables y la comparación contra la referencia; se excluyen 48 pares condado-año de Georgia (2025) con nombres incompatibles en vez de reasignarlos por intuición.</li>
      <li><strong>Cambio climático y no estacionariedad.</strong> El modelo aprende de 2000–2025; si el clima o la urbanización cambian el patrón, el desempeño histórico puede no repetirse en 2027.</li>
      <li><strong>Alcance del resultado.</strong> La evaluación 2024–2025 es retrospectiva y el modelo final se reentrena con esos años, por lo que su desempeño futuro no está garantizado.</li>
    </ul>
  </section>;
}
