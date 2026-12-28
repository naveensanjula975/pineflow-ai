-- Runs once, as the postgres superuser, when the local data volume is created.
-- The application role is not a superuser because superusers bypass row-level security.
CREATE ROLE pineflow_app LOGIN PASSWORD 'pineflow_dev' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE pineflow OWNER pineflow_app;
CREATE DATABASE pineflow_test OWNER pineflow_app;
