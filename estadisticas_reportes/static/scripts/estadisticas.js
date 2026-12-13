(function () {
  const canvas = document.querySelector("#productos-rotacion-chart");
  if (!canvas || typeof Chart === "undefined") return;

  const labelsElement = document.querySelector("#productos-labels");
  const unidadesElement = document.querySelector("#productos-unidades");
  const kilosElement = document.querySelector("#productos-kilos");
  if (!labelsElement || !unidadesElement || !kilosElement) return;

  const labels = JSON.parse(labelsElement.textContent);
  const unidades = JSON.parse(unidadesElement.textContent);
  const kilos = JSON.parse(kilosElement.textContent);

  new Chart(canvas, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [
        {
          label: "Unidades vendidas",
          data: unidades,
          backgroundColor: "rgba(84, 120, 90, 0.78)",
          borderColor: "#54785a",
          borderWidth: 1,
          borderRadius: 6,
        },
        {
          label: "Kg vendidos",
          data: kilos,
          yAxisID: "yKilos",
          backgroundColor: "rgba(128, 96, 0, 0.72)",
          borderColor: "#806000",
          borderWidth: 1,
          borderRadius: 6,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          display: true,
        },
      },
      scales: {
        y: {
          beginAtZero: true,
          ticks: {
            precision: 0,
          },
        },
        yKilos: {
          beginAtZero: true,
          position: "right",
          grid: {
            drawOnChartArea: false,
          },
        },
      },
    },
  });
})();
