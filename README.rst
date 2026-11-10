==========
Squeak API
==========

The Squeak backend mostly consists of a `GraphQL`_ API that is implemented in Python.
While the authoritative code is Python, we provide a way to generate the API definition
with full documentation from the code, using the GraphQL schema definition language.
This is the recommended way to access information about the API endpoints.

To generate the definition, install the required dependencies via
:code:`pip3 install -r requirements.txt` and run the command :code:`make schema`.
This will create a folder :code:`schema` with the according GraphQL files
(entrypoints are :code:`schema.gql` and :code:`mutation.gql`).

.. _GraphQL: https://graphql.org/


Installing Dependencies
=======================

Some dependecies are stored in a private mypy registry. For access you most likely
need to create a personal access token on Gitea and use it a password.
You can find this in your [user settings](https://git.fsmi.org/user/settings/applications).

If you are using uv, run `uv auth login https://git.fsmi.org/api/packages/arlene/pypi/simple/ --token`.

Otherwise checkout the [pip docs](https://pip.pypa.io/en/stable/topics/authentication/) for assistance.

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
Thus, we need to create the local user in psql:

.. code::

    CREATE USER <local user> CREATEDB;


Setup for Local Test Server
===========================

First, all Python dependencies of the server need to be installed.
Additionally, we use uvicorn to start a test server.
The dependencies can be installed with pip:

.. code::

  pip3 install -r requirements.txt
  pip3 install -r requirements-arlene.txt
  pip3 install uvicorn

Next, we need to configure the test setup for the database as described in the according section.

To start the server, a value for the secret key and url must be available in the configuration file.
For this, add a file :code:`config.cfg` to the current folder with the following content:

.. code::

  [general]
  secret-key = test

  [database]
  url = postgres://<user>@/squeak_test?host=/run/postgresql

  [files]
  file-path = .

Now, a local test server can be started with the following command:

.. code::

  uvicorn squeak_api.asgi:application

After successful startup, the server should output its URL (probably something like `http://127.0.0.1:8000`).
To verify that the server is working, we can send a test request with curl:

.. code::

  curl --header "Content-Type: application/json" --data '{"query": "{ config { siteName } }"}' http://127.0.0.1:8000

The answer should look like this: :code:`{"data":{"config":{"siteName":"Squeak"}}}`

For most queries, the server also requires a working database:

.. code::

  psql dbname=postgres -c "CREATE DATABASE squeak_test;"

After the database is created, we need to initialize the schema:

.. code::

  psql dbname=squeak_test
  \i database/types.sql
  \i database/tables.sql
  \i database/views.sql


Contributing
============

You can contribute to the project by opening a pull request, which needs to be reviewed by one of the maintainers.
The maintainers can be contacted via the mailing list `squeak@fsmi.uni-karlsruhe.de`_.

.. _squeak@fsmi.uni-karlsruhe.de: mailto:squeak@fsmi.uni-karlsruhe.de

The source code is written in Python with PostgreSQL as database backend.
We have currently the following non-Python dependencies, which are available e.g. as debian packages:

.. code::

  ghostscript postgresql libldap2-dev libsasl2-dev slapd wkhtmltopdf latexmk

The :code:`TexMetadata` plugin also requires a working TeX installation, such as :code:`texlive`.

The Python dependencies (including developer dependencies) can be installed with pip using the following command:

.. code::

  pip3 install -r requirements-dev.txt
  pip3 install -r requirements-dev-arlene.txt

We use a few tools for static typechecking, linting and more.
For all source code changes, please run the following command in the top-level directory and fix any occurring errors:

.. code::

  make check

If you receive an AssertionError from mypy, consider removing the :code:`.mypy_cache/` directory and running the command again.

Furthermore, any commits submitted in a pull request should be logical units of functionality
(this can be achieved e.g. by reorganising the commits with :code:`git rebase -i <base branch>`).
Specifically, each commit that adds functionality should also contain all associated tests.

We use automated tests and aim for a test coverage as high as possible.
Please try to add tests for any new functionality.
To execute our test suit and report the coverage, run the following command:

.. code::

  make test
  coverage report -m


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
