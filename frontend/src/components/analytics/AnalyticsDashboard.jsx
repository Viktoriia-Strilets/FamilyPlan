import React, { useEffect, useMemo, useState } from 'react';

import {
  getReports,
  getForecast,
  getCategoryStatistics,
} from '../../api/analyticsService';


const getCurrentPeriod = () => {
  const now = new Date();

  return [
    now.getFullYear(),
    String(now.getMonth() + 1).padStart(2, '0'),
  ].join('-');
};


const money = value => {
  if (value === null || value === undefined) {
    return '—';
  }

  return `${Number(value).toLocaleString('uk-UA', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })} ₴`;
};


export default function AnalyticsDashboard() {
  const [reports, setReports] = useState([]);
  const [forecast, setForecast] = useState(null);
  const [categories, setCategories] = useState([]);

  const [period, setPeriod] = useState(getCurrentPeriod());

  const [loading, setLoading] = useState(true);
  const [categoriesLoading, setCategoriesLoading] = useState(false);

  const [error, setError] = useState('');

  // Завантаження звітів і прогнозу.
  useEffect(() => {
    let active = true;

    const loadAnalytics = async () => {
      setLoading(true);
      setError('');

      try {
        const [reportData, forecastData] = await Promise.all([
          getReports(),
          getForecast(),
        ]);

        if (!active) return;

        setReports(
          Array.isArray(reportData) ? reportData : []
        );

        setForecast(forecastData);
      } catch (e) {
        if (active) {
          setError(
            e.message || 'Не вдалося завантажити аналітику'
          );
        }
      } finally {
        if (active) {
          setLoading(false);
        }
      }
    };

    loadAnalytics();

    return () => {
      active = false;
    };
  }, []);

  // Завантаження статистики для вибраного місяця.
  useEffect(() => {
    let active = true;

    const loadCategories = async () => {
      setCategoriesLoading(true);

      try {
        const data = await getCategoryStatistics(period);

        if (active) {
          setCategories(
            Array.isArray(data) ? data : []
          );
        }
      } catch (e) {
        if (active) {
          setCategories([]);
          setError(
            e.message || 'Не вдалося завантажити статистику категорій'
          );
        }
      } finally {
        if (active) {
          setCategoriesLoading(false);
        }
      }
    };

    loadCategories();

    return () => {
      active = false;
    };
  }, [period]);

  // Загальні показники за всіма автоматичними звітами.
  const total = useMemo(
    () => reports.reduce(
      (sum, report) => sum + Number(report.total_spent || 0),
      0
    ),
    [reports]
  );

  const average = reports.length
    ? total / reports.length
    : 0;

  const maxCategory = Math.max(
    ...categories.map(
      category => Number(category.total_amount || 0)
    ),
    1
  );

  if (loading) {
    return (
      <div className="panel">
        <div className="skeleton-line" />
        <div className="skeleton-block" />
      </div>
    );
  }

  return (
    <section className="page-section">

      <div className="page-heading">
        <div>
          <span className="eyebrow">
            ФІНАНСОВА КАРТИНА
          </span>

          <h1>Аналітика та звіти</h1>

          <p>
            Автоматичний аналіз витрат родини,
            статистика за категоріями та прогноз
            майбутніх витрат.
          </p>
        </div>

        <span className="heading-icon">▥</span>
      </div>

      {error && (
        <div className="alert alert-error">
          {error}
        </div>
      )}

      {/* Загальні показники */}
      <div className="stats-grid analytics-stats">

        <article className="stat-card">
          <span>Кількість звітів</span>
          <strong>{reports.length}</strong>
          <small>Автоматично сформовані місячні звіти</small>
        </article>

        <article className="stat-card">
          <span>Загальні витрати</span>
          <strong>{money(total)}</strong>
          <small>За всіма звітними періодами</small>
        </article>

        <article className="stat-card">
          <span>Середні витрати</span>
          <strong>{money(average)}</strong>
          <small>У середньому за один звітний місяць</small>
        </article>

        <article className="stat-card accent-stat">
          <span>Прогноз на місяць</span>

          <strong>
            {forecast?.predicted_amount != null
              ? money(forecast.predicted_amount)
              : '—'}
          </strong>

          <small>
            {forecast?.period || 'Недоступно'}
          </small>
        </article>

      </div>

      <div className="content-grid">

        {/* Прогноз */}
        <section className="panel">

          <div className="panel-heading">
            <div>
              <h2>Прогноз витрат</h2>
              <p>
                Розрахунок на основі попередніх
                фактичних витрат.
              </p>
            </div>

            <span className="panel-icon">↗</span>
          </div>

          {forecast?.predicted_amount != null ? (
            <div className="forecast-highlight">
              <strong>
                {money(forecast.predicted_amount)}
              </strong>

              <p>
                {forecast.basis_description}
              </p>
            </div>
          ) : (
            <p className="empty-state">
              {forecast?.basis_description ||
                'Недостатньо даних для формування прогнозу.'}
            </p>
          )}

        </section>

        {/* Категорії */}
        <section className="panel">

          <div className="panel-heading">
            <div>
              <h2>Витрати за категоріями</h2>
              <p>
                Статистика фактичних витрат за вибраний місяць.
              </p>
            </div>
          </div>

          <label className="period-picker">
            Звітний період

            <input
              type="month"
              value={period}
              onChange={e => setPeriod(e.target.value)}
            />
          </label>

          {categoriesLoading ? (
            <p className="empty-state compact">
              Завантаження статистики...
            </p>
          ) : categories.length ? (
            <div className="category-chart">

              {categories.map(category => (
                <div
                  className="category-bar-row"
                  key={category.category}
                >

                  <div className="category-bar-label">
                    <strong>{category.category}</strong>

                    <span>
                      {money(category.total_amount)}
                      {' · '}
                      {Number(category.percentage || 0).toFixed(1)}%
                    </span>
                  </div>

                  <div className="progress-track">
                    <span
                      style={{
                        width: `${Math.min(
                          100,
                          Number(category.total_amount || 0)
                            / maxCategory * 100
                        )}%`,
                      }}
                    />
                  </div>

                </div>
              ))}

            </div>
          ) : (
            <p className="empty-state compact">
              Для цього місяця ще немає фактичних витрат.
            </p>
          )}

        </section>

      </div>

      {/* Історія звітів */}
      <section className="panel">

        <div className="panel-heading">
          <div>
            <h2>Історія звітів</h2>
            <p>
              Звіти автоматично формуються після
              отримання даних про фактичні витрати.
            </p>
          </div>

          <span className="count-pill">
            {reports.length}
          </span>
        </div>

        {!reports.length ? (
          <p className="empty-state">
            Звітів ще немає. Додайте фактичні витрати
            у розділі бюджету, щоб система сформувала
            перший звіт.
          </p>
        ) : (
          <div className="report-list">

            {reports.map(report => (
              <article
                className="report-row"
                key={report.id}
              >

                <div>
                  <strong>{report.period}</strong>

                  <span>
                    {report.recommendations_text ||
                      'Автоматичний звіт за фактичними витратами'}
                  </span>
                </div>

                <strong>
                  {money(report.total_spent)}
                </strong>

              </article>
            ))}

          </div>
        )}

      </section>

    </section>
  );
}