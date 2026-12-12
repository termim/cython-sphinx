{{ fullname | escape | underline }}

.. cython:automodule:: {{ source_module }}

{% block attributes %}
{%- if attributes %}
.. rubric:: {{ _('Module Attributes') }}

.. cython:autosummary::
{% for item in attributes %}
   {{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}

{%- block functions %}
{%- if functions %}
.. rubric:: {{ _('Functions') }}

.. cython:autosummary::
{% for item in functions %}
   {{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}

{%- block classes %}
{%- if classes %}
.. rubric:: {{ _('Classes') }}

.. cython:autosummary::
{% for item in classes %}
   {{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}

{%- block exceptions %}
{%- if exceptions %}
.. rubric:: {{ _('Exceptions') }}

.. cython:autosummary::
{% for item in exceptions %}
   {{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}

{%- block types %}
{%- if types %}
.. rubric:: {{ _('Types') }}

.. cython:autosummary::
{% for item in types %}
   {{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}

{%- block modules %}
{%- if modules %}
.. rubric:: {{ _('Modules') }}

.. cython:autosummary::
   :toctree:
   :recursive:
{% for item in modules %}
   {{ item }}
{%- endfor %}
{% endif %}
{%- endblock %}
