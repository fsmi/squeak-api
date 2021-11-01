==========
Squeak API
==========

Setup for Test Database
=======================


Our tests expect a specific database setup.
The setup can be done with the following steps:

If not already present, the :code:`postgresql` repository needs
to be installed for a working PostgreSQL server.

Enter the psql command line as :code:`postgres` user:

.. code::

    sudo -i -u postgres
    psql

The tests assume the current user for database login.
We need to create the local user and a test database in psql:

.. code::

    CREATE USER <local user> CREATEDB;
    CREATE DATABASE squeak_test;


Setup for Test Server
=====================

First, all Python dependencies of the server need to be installed.
Additionally, we use uvicorn to start a test server.
The dependencies can be installed with pip:

.. code::

  pip3 install -r requirements.txt
  pip3 install uvicorn

We need to configure the test setup for the database as described in the according section.
If the server should be able to respond to database-related queries, we need to additionally initialize the database schema,
which can be done with the following SQL commands (note that this requires eihter login as the :code:`postgres` user or according permissions for the local user):

.. code::

    CREATE EXTENSION pgcrypto;
    CREATE EXTENSION hstore;
    \i database/types.sql
    \i database/tables.sql

To start the server, a value for the secret key and dsn must be available in the configuration file.
In :code:`squeak_api/defaults.cfg`, apply the changes

.. code::

  - secret-key =
  + secret-key = test

and

.. code::

  - dsn =
  + dsn = dbname=squeak_test


Now, a local test server can be started with the following command:

.. code::

  uvicorn squeak_api.asgi:application

After succesful startup, the server should output its URL (probably something like `http://127.0.0.1:8000`).
To verify that the server is working, we can send a test request with curl:

.. code::

  curl --header "Content-Type: application/json" --data '{"query": "{ config { siteName } }"}' http://127.0.0.1:8000

The answer should look like this: :code:`{"data":{"config":{"siteName":"Squeak"}}}`


License
=======

This program is free software; you can redistribute it and/or
modify it under the terms of the GNU General Public License
as published by the Free Software Foundation; version 3
of the License only.

This program is distributed in the hope that it will be useful,
but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License along
with this program; if not, write to the Free Software Foundation, Inc.,
51 Franklin Street, Fifth Floor, Boston, MA 02110-1301 USA.
